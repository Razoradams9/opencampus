"""Academic assistant orchestration (M6.1, grounded by M6.2 retrieval).

send_message: limits -> conversation + history -> permitted context ->
model -> persist question and answer together. Nothing is stored unless the
model produced an answer, so a failure can never look like a reply.
"""

import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.ai import conversations, prompts, retrieval
from app.ai.providers.base import ChatTurn, GenerationRequest, LLMProvider, ProviderError
from app.api.deps import TenantContext
from app.core.config import Settings
from app.core.errors import ApiError
from app.models import AIMessage, AcademicStatus, Course, MembershipRole, Subject
from app.schemas.ai import SourceRef
from app.services.academic import access
from app.services.rate_limit import get_rate_limiter

log = logging.getLogger("opencampus.ai")

_STATUS = {"ai_refused": 422, "ai_busy": 503, "ai_unreachable": 503, "ai_misconfigured": 503, "ai_empty": 502, "ai_provider_error": 502}


def require_provider(provider: LLMProvider | None) -> LLMProvider:
    if provider is None:
        raise ApiError(503, "ai_unavailable", "The AI assistant is not configured for this OpenCampus installation.")
    return provider


def member_context(db: Session, tenant: TenantContext) -> prompts.MemberContext:
    """What the assistant may know about the member: name, role, and the
    subjects their enrolments (students) or teaching assignments (faculty)
    grant. Admins get no subject list (their scope is the institution)."""
    me, iid = tenant.membership.id, tenant.institution_id
    query = (
        select(Subject.code, Subject.name, Subject.semester, Course.code)
        .join(Course, and_(Course.institution_id == Subject.institution_id, Course.id == Subject.course_id))
        .where(Subject.institution_id == iid, Subject.status == AcademicStatus.active, Course.status == AcademicStatus.active)
    )
    if tenant.role == MembershipRole.student:
        query = query.where(access.enrolled_in_course(me, Subject.institution_id, Subject.course_id))
    elif tenant.role == MembershipRole.faculty:
        query = query.where(access.teaches_subject(me, Subject.institution_id, Subject.id))
    else:
        query = None
    subjects = [f"{code} {name} ({course}, semester {sem})" for code, name, sem, course in db.execute(query.order_by(Subject.code))] if query is not None else []
    return prompts.MemberContext(
        first_name=tenant.user.full_name.split(" ")[0],
        role={"student": "student", "faculty": "faculty member", "college_admin": "college administrator"}[tenant.role.value],
        institution=tenant.institution.name,
        subjects=subjects,
    )


@dataclass
class Exchange:
    user_message: AIMessage
    assistant_message: AIMessage


def gather_context(db: Session, tenant: TenantContext, question: str) -> tuple[list[str], dict]:
    """Context blocks for the user turn: who is asking, and the records they
    may see that match the question (M6.2)."""
    found = retrieval.retrieve(db, tenant, question)
    return [prompts.member_block(member_context(db, tenant)), prompts.records_block(found.records)], {"records": found.records}


_CITATION = re.compile(r"\[(S\d+)\]")


def finalise(text: str, meta: dict) -> tuple[str, dict]:
    """Keep only citations of records that were actually supplied; drop any
    other [S#] the model wrote, and record which supplied ones it cited."""
    records = meta.get("records", [])
    valid = {r.tag for r in records}
    cited = {tag for tag in _CITATION.findall(text) if tag in valid}
    # Remove an invented tag together with the space before it.
    cleaned = re.sub(r" ?\[(S\d+)\]", lambda m: m.group(0) if m.group(1) in valid else "", text)
    cleaned = re.sub(r"[ \t]+([.,;:])", r"\1", cleaned)
    sources = [source_ref(r, cited=r.tag in cited) for r in records]
    return cleaned, {"sources": [s.model_dump(mode="json") for s in sources] if sources else None}


def source_ref(r, *, cited: bool = False) -> SourceRef:
    return SourceRef(tag=r.tag, kind=r.kind, id=r.id, title=r.title, subject=r.subject, subject_id=r.subject_id, detail=r.detail, cited=cited)


def send_message(
    db: Session, settings: Settings, provider: LLMProvider | None, tenant: TenantContext,
    conversation_id: uuid.UUID, content: str, style: str,
) -> Exchange:
    provider = require_provider(provider)
    conversation = conversations.get_owned(db, tenant, conversation_id)
    limiter = get_rate_limiter(settings)
    limiter.hit(limiter.buckets(settings.rl_ai_user, f"{tenant.institution_id}:{tenant.user.id}"))

    history = [ChatTurn(role=m.role.value, content=m.content) for m in conversations.recent_history(db, tenant, conversation)]
    context_blocks, meta = gather_context(db, tenant, content)
    request = GenerationRequest(
        system=prompts.SYSTEM_PROMPT,
        history=history,
        user_blocks=[*context_blocks, prompts.question_block(content, style)],
        max_output_tokens=settings.ai.max_output_tokens,
    )
    db.commit()  # don't hold a transaction open across the model call
    try:
        result = provider.generate(request)
    except ProviderError as exc:
        log.info("AI generation failed: %s", exc.code)
        raise ApiError(_STATUS.get(exc.code, 502), exc.code, exc.message) from None

    answer, extra = finalise(result.text, meta)
    user_msg, bot_msg = conversations.append_exchange(
        db, tenant, conversation.id, content, answer, model=result.model,
        input_tokens=result.input_tokens, output_tokens=result.output_tokens, extra=extra,
    )
    return Exchange(user_msg, bot_msg)

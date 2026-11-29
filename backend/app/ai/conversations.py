"""Conversation persistence. Every query filters by the session's institution
AND user; RLS enforces the same pair underneath."""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.errors import ApiError
from app.models import AIConversation, AIMessage, AIMessageRole

DEFAULT_TITLE = "New conversation"
HISTORY_TURNS = 20  # earlier messages sent back to the model


def _owned(tenant: TenantContext):
    return (AIConversation.institution_id == tenant.institution_id, AIConversation.user_id == tenant.user.id)


def get_owned(db: Session, tenant: TenantContext, conversation_id: uuid.UUID, *, lock: bool = False) -> AIConversation:
    query = select(AIConversation).where(AIConversation.id == conversation_id, *_owned(tenant))
    conversation = db.scalar(query.with_for_update() if lock else query)
    if conversation is None:  # someone else's conversation is indistinguishable from none
        raise ApiError(404, "conversation_not_found", "Conversation not found")
    return conversation


def create(db: Session, tenant: TenantContext, title: str | None) -> AIConversation:
    conversation = AIConversation(institution_id=tenant.institution_id, user_id=tenant.user.id, title=title or DEFAULT_TITLE)
    db.add(conversation)
    db.flush()
    db.commit()
    return conversation


def list_owned(db: Session, tenant: TenantContext, *, limit: int, offset: int):
    counts = (
        select(AIMessage.conversation_id, func.count().label("n"))
        .where(AIMessage.institution_id == tenant.institution_id, AIMessage.user_id == tenant.user.id)
        .group_by(AIMessage.conversation_id)
        .subquery()
    )
    rows = db.execute(
        select(AIConversation, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.conversation_id == AIConversation.id)
        .where(*_owned(tenant))
        .order_by(AIConversation.updated_at.desc(), AIConversation.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows)


def messages(db: Session, tenant: TenantContext, conversation: AIConversation) -> list[AIMessage]:
    return list(
        db.scalars(
            select(AIMessage)
            .where(
                AIMessage.institution_id == tenant.institution_id,
                AIMessage.user_id == tenant.user.id,
                AIMessage.conversation_id == conversation.id,
            )
            .order_by(AIMessage.position)
        )
    )


def recent_history(db: Session, tenant: TenantContext, conversation: AIConversation) -> list[AIMessage]:
    latest = list(
        db.scalars(
            select(AIMessage)
            .where(AIMessage.institution_id == tenant.institution_id, AIMessage.user_id == tenant.user.id, AIMessage.conversation_id == conversation.id)
            .order_by(AIMessage.position.desc())
            .limit(HISTORY_TURNS)
        )
    )
    latest.reverse()
    # The model expects alternating turns starting with the user.
    while latest and latest[0].role != AIMessageRole.user:
        latest.pop(0)
    return latest


def append_exchange(
    db: Session, tenant: TenantContext, conversation_id: uuid.UUID, question: str, answer: str, *, model: str,
    input_tokens: int, output_tokens: int, extra: dict | None = None,
) -> tuple[AIMessage, AIMessage]:
    """Store question and answer together, only after the model succeeded."""
    conversation = get_owned(db, tenant, conversation_id, lock=True)  # serialises concurrent sends
    last = db.scalar(select(func.max(AIMessage.position)).where(AIMessage.conversation_id == conversation.id)) or 0
    common = dict(institution_id=tenant.institution_id, conversation_id=conversation.id, user_id=tenant.user.id)
    user_msg = AIMessage(**common, position=last + 1, role=AIMessageRole.user, content=question)
    bot_msg = AIMessage(**common, position=last + 2, role=AIMessageRole.assistant, content=answer, model=model,
                        input_tokens=input_tokens, output_tokens=output_tokens, **(extra or {}))
    db.add_all([user_msg, bot_msg])
    if conversation.title == DEFAULT_TITLE:
        first_line = " ".join(question.split())
        conversation.title = (first_line[:77] + "…") if len(first_line) > 80 else first_line
    conversation.updated_at = func.now()
    db.flush()
    db.commit()
    return user_msg, bot_msg


def delete_owned(db: Session, tenant: TenantContext, conversation_id: uuid.UUID) -> None:
    conversation = get_owned(db, tenant, conversation_id)
    db.execute(delete(AIConversation).where(AIConversation.id == conversation.id, *_owned(tenant)))
    db.commit()

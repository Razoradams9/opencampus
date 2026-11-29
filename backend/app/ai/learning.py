"""Personalised learning intelligence (M6.3): transparent rules over real records.

Everything here is computed from the student's own, current records:
published assignments and their own submissions, published resources and
upcoming classes in their active enrolments. Nothing estimates ability,
predicts grades, profiles behaviour or compares students. Each
recommendation names the rule that produced it and the records it rests on.
The optional model step (explain_plan) only rephrases these
recommendations; it is given nothing else.
"""

import hashlib
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.ai import prompts
from app.ai.assistant import require_provider
from app.ai.providers.base import GenerationRequest, LLMProvider, ProviderError
from app.api.deps import TenantContext
from app.core.config import Settings
from app.core.errors import ApiError, forbidden
from app.core.security import utcnow
from app.models import AcademicStatus, ClassSession, Course, MembershipRole, SessionStatus, Subject
from app.schemas.learning import PlanExplanation, Recommendation, RecordRef, SessionItem, StudyOverview, SubjectProgress, TaskItem
from app.services.academic import access
from app.services.academic import coursework, resources, timetable
from app.services.rate_limit import get_rate_limiter

NEW_WINDOW = timedelta(days=7)
SOON = timedelta(days=3)
MAX_RECOMMENDATIONS = 6
_PRIORITY = {"high": 0, "medium": 1, "low": 2}


def _rid(rule: str, *ids) -> str:
    return rule + ":" + hashlib.sha256("|".join(str(i) for i in ids).encode()).hexdigest()[:12]


def _state(a) -> str:
    if a.me.status == "graded":
        return "graded"
    if a.me.status == "submitted":
        return "submitted"
    if a.window == "open":
        return "upcoming"
    return "overdue_open" if a.window == "late" else "overdue_closed"


def overview(db: Session, tenant: TenantContext) -> StudyOverview:
    if tenant.role != MembershipRole.student:
        raise forbidden("students_only", "The study overview is for students")
    now = utcnow()
    me, iid = tenant.membership.id, tenant.institution_id

    work = [a for a in coursework.list_mine(db, tenant) if a.status.value == "published"]
    mats = resources.list_available(db, tenant, None)
    subjects = list(
        db.execute(
            select(Subject, Course)
            .join(Course, and_(Course.institution_id == Subject.institution_id, Course.id == Subject.course_id))
            .where(Subject.institution_id == iid, Subject.status == AcademicStatus.active, Course.status == AcademicStatus.active,
                   access.enrolled_in_course(me, Subject.institution_id, Subject.course_id))
            .order_by(Subject.semester, Subject.code)
        )
    )
    zone = timetable.institution_zone(tenant.institution)
    sessions = list(
        db.execute(
            timetable._session_base(iid)
            .where(timetable._personal_condition(me), ClassSession.status == SessionStatus.scheduled,
                   ClassSession.end_at > now, ClassSession.start_at < now + timedelta(days=7))
            .order_by(ClassSession.start_at)
        )
    )

    tasks = [
        TaskItem(id=a.id, title=a.title, subject_code=a.subject.code, subject_id=a.subject.id, due_at=a.due_at, state=_state(a),
                 is_late=a.me.is_late, marks=a.me.grade.marks_awarded if a.me.grade else None, max_marks=a.max_marks)
        for a in work
    ]
    session_items = [
        SessionItem(id=s.id, subject_code=subj.code, subject_name=subj.name, start_at=s.start_at, end_at=s.end_at,
                    room=(f"{room.name}{', ' + room.building if room.building else ''}" if room else None))
        for s, _a, _c, subj, _tid, _tname, room in sessions
    ]

    by_subject_mats = defaultdict(list)
    for r in mats:
        by_subject_mats[r.subject.id].append(r)
    by_subject_work = defaultdict(list)
    for a in work:
        by_subject_work[a.subject.id].append(a)
    next_session = {}
    for s, _a, _c, subj, *_ in sessions:
        next_session.setdefault(subj.id, s.start_at)

    progress = [
        SubjectProgress(
            subject_id=subj.id, code=subj.code, name=subj.name, course_code=course.code,
            resources=len(by_subject_mats[subj.id]),
            new_resources=sum(1 for r in by_subject_mats[subj.id] if r.published_at and r.published_at > now - NEW_WINDOW),
            assignments=len(by_subject_work[subj.id]),
            submitted=sum(1 for a in by_subject_work[subj.id] if a.me.attempts > 0),
            graded=sum(1 for a in by_subject_work[subj.id] if a.me.status == "graded"),
            next_session_at=next_session.get(subj.id),
        )
        for subj, course in subjects
    ]

    recs = _recommendations(now, zone, work, mats, sessions)
    counts = {
        "upcoming": sum(t.state == "upcoming" for t in tasks),
        "overdue": sum(t.state.startswith("overdue") for t in tasks),
        "submitted": sum(t.state == "submitted" for t in tasks),
        "graded": sum(t.state == "graded" for t in tasks),
        "resources": len(mats),
        "sessions_next_7_days": len(session_items),
    }
    return StudyOverview(generated_at=now, counts=counts, tasks=tasks, sessions=session_items, subjects=progress, recommendations=recs)


def _resource_refs(mats, subject_id, limit=2) -> list[RecordRef]:
    picks = sorted((r for r in mats if r.subject.id == subject_id), key=lambda r: r.published_at or datetime.min, reverse=True)[:limit]
    return [RecordRef(kind="resource", id=r.id, title=r.title, subject_id=subject_id) for r in picks]


def _recommendations(now, zone, work, mats, sessions) -> list[Recommendation]:
    recs: list[Recommendation] = []

    def add(rule, title, explanation, subject, priority, refs, until):
        recs.append(Recommendation(
            id=_rid(rule, *[r.id for r in refs]), rule=rule, title=title, explanation=explanation,
            subject_code=subject.code if subject else None, subject_id=subject.id if subject else None,
            priority=priority, references=refs, created_at=now, relevant_until=until,
        ))

    for a in work:
        ref = RecordRef(kind="assignment", id=a.id, title=a.title, subject_id=a.subject.id)
        not_started = a.me.attempts == 0
        if not_started and a.window == "open" and a.due_at - now <= SOON:
            hours = max(1, int((a.due_at - now).total_seconds() // 3600))
            when = f"in {hours} hours" if hours < 48 else f"in {hours // 24} days"
            add("deadline_soon", f"Submit “{a.title}”", f"It is due {when} and you have not submitted yet.", a.subject, "high", [ref], a.due_at)
            material = _resource_refs(mats, a.subject.id)
            if material:
                add("review_before_deadline", f"Review {a.subject.code} material before “{a.title}”",
                    f"These are the most recent published resources in {a.subject.code}, the subject this assignment belongs to.",
                    a.subject, "medium", [ref, *material], a.due_at)
        elif not_started and a.window == "late":
            until = a.late_cutoff_at
            extra = f" until {a.late_cutoff_at.astimezone(zone):%a %d %b %H:%M}" if until else ""
            add("late_window_open", f"Late submission still possible for “{a.title}”",
                f"The deadline has passed, but this assignment still accepts late work{extra}. It will be marked late.",
                a.subject, "high", [ref], until)
        if a.me.grade and a.me.grade.feedback and a.me.grade.graded_at > now - NEW_WINDOW:
            add("read_feedback", f"Read the feedback on “{a.title}”",
                f"Your work was graded {a.me.grade.marks_awarded:g}/{a.max_marks:g} with written feedback in the last week.",
                a.subject, "low", [ref], a.me.grade.graded_at + timedelta(days=14))

    fresh = defaultdict(list)
    for r in mats:
        if r.published_at and r.published_at > now - NEW_WINDOW:
            fresh[r.subject.id].append(r)
    for _sid, items in fresh.items():
        subj = items[0].subject
        refs = [RecordRef(kind="resource", id=r.id, title=r.title, subject_id=subj.id) for r in items[:3]]
        add("new_material", f"New in {subj.code}: {len(items)} resource{'s' if len(items) != 1 else ''}",
            f"Published in {subj.name} during the last 7 days.", subj, "medium", refs,
            max(r.published_at for r in items) + NEW_WINDOW)

    seen_subjects = set()
    for s, _a, _c, subj, _tid, _tname, _room in sessions:
        if subj.id in seen_subjects or s.start_at - now > timedelta(hours=48):
            continue
        seen_subjects.add(subj.id)
        material = _resource_refs(mats, subj.id)
        local = s.start_at.astimezone(zone)
        add("prepare_class", f"Prepare for {subj.code} on {local:%a %H:%M}",
            f"You have a {subj.name} class within two days." + (" These are its latest materials." if material else ""),
            subj, "medium", [RecordRef(kind="session", id=s.id, title=f"{subj.code} class {local:%a %d %b %H:%M}", subject_id=subj.id), *material],
            s.start_at)

    recs.sort(key=lambda r: (_PRIORITY[r.priority], r.relevant_until or now + timedelta(days=365)))
    return recs[:MAX_RECOMMENDATIONS]


PLAN_SYSTEM = prompts.SYSTEM_PROMPT + """

For this request you are writing a short study plan. Use only the recommendations given in <study_recommendations>; do not add tasks, deadlines, grades or materials that are not listed there, and do not judge the student's ability. Order them sensibly, keep it under 150 words, and refer to items by their titles."""


def explain_plan(db: Session, settings: Settings, provider: LLMProvider | None, tenant: TenantContext) -> PlanExplanation:
    provider = require_provider(provider)
    data = overview(db, tenant)
    if not data.recommendations:
        return PlanExplanation(text="You have no recommendations right now: nothing is due soon and there is no new material.", based_on=[])
    limiter = get_rate_limiter(settings)
    limiter.hit(limiter.buckets(settings.rl_ai_user, f"{tenant.institution_id}:{tenant.user.id}"))
    lines = [
        f"- [{r.priority}] {prompts.escape(r.title)} — {prompts.escape(r.explanation)}"
        + (f" (relevant until {r.relevant_until.isoformat()})" if r.relevant_until else "")
        for r in data.recommendations
    ]
    request = GenerationRequest(
        system=PLAN_SYSTEM, history=[],
        user_blocks=["<study_recommendations>\n" + "\n".join(lines) + "\n</study_recommendations>", "Turn these into a short plan for the next few days."],
        max_output_tokens=settings.ai.max_output_tokens,
    )
    db.commit()
    try:
        result = provider.generate(request)
    except ProviderError as exc:
        from app.ai.assistant import _STATUS

        raise ApiError(_STATUS.get(exc.code, 502), exc.code, exc.message) from None
    return PlanExplanation(text=result.text, based_on=[r.id for r in data.recommendations])

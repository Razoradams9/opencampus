"""Turn one outbox event into notifications. Runs after the originating
transaction committed, in its own session and the event's tenant context.
Never raises: failures are counted on the event and logged by event id and
kind only (no titles, bodies or names in logs)."""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.db.session import session_factory, set_db_context
from app.models import (
    Announcement,
    Assignment,
    ClassSession,
    Community,
    DiscussionReply,
    DiscussionThread,
    Institution,
    Membership,
    Notification,
    NotificationEvent,
    NotificationKind,
    NotificationPreference,
    Subject,
    Submission,
    SubmissionGrade,
    User,
)
from app.notifications import recipients as R

log = logging.getLogger("opencampus.notifications")

# Optional categories (user preferences). None = essential, always delivered.
CATEGORY: dict[NotificationKind, str | None] = {
    NotificationKind.announcement_published: "announcements",
    NotificationKind.assignment_published: "assignments",
    NotificationKind.submission_received: "assignments",
    NotificationKind.submission_graded: "assignments",
    NotificationKind.assignment_due_soon: "assignment_reminders",
    NotificationKind.session_changed: "timetable",
    NotificationKind.session_cancelled: "timetable",
    NotificationKind.community_thread: "community",
    NotificationKind.community_reply: "community",
    NotificationKind.membership_changed: None,
}
MAX_ATTEMPTS = 5


@dataclass
class Draft:
    recipients: list[R.Recipient]
    title: str
    message: str
    ref_kind: str | None
    ref_id: uuid.UUID | None
    dedupe: str  # unique per recipient
    expires_at: datetime | None = None


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _name(db: Session, user_id) -> str:
    return db.scalar(select(User.full_name).where(User.id == user_id)) or "Someone"


def _local(db: Session, institution_id, when: datetime) -> str:
    from app.services.academic.timetable import institution_zone

    zone = institution_zone(db.get(Institution, institution_id))
    return f"{when.astimezone(zone):%a %d %b, %H:%M}"


# ---- Builders: event -> draft (None = nothing to send) -------------------------------------


def _announcement(db, ev) -> Draft | None:
    a = db.get(Announcement, ev.ref_id)
    if a is None or a.status.value != "published":
        return None
    prefix = {"urgent": "Urgent: ", "important": "Important: "}.get(a.priority.value, "")
    return Draft(R.announcement_audience(db, a), _clip(prefix + a.title, 200), _clip(a.body, 240), "announcement", a.id, f"announcement:{a.id}", a.expires_at)


def _assignment_published(db, ev) -> Draft | None:
    a = db.get(Assignment, ev.ref_id)
    if a is None or a.status.value != "published":
        return None
    code = db.scalar(select(Subject.code).where(Subject.id == a.subject_id))
    return Draft(R.students_of_course(db, a.institution_id, a.course_id), _clip(f"New assignment in {code}: {a.title}", 200),
                 f"Due {_local(db, a.institution_id, a.due_at)}.", "assignment", a.id, f"assignment:{a.id}:published", a.due_at)


def _submission_received(db, ev) -> Draft | None:
    s = db.get(Submission, ev.ref_id)
    if s is None:
        return None
    a = db.get(Assignment, s.assignment_id)
    student = db.scalar(select(User.full_name).join(Membership, Membership.user_id == User.id).where(Membership.id == s.student_membership_id))
    late = " (late)" if s.is_late else ""
    return Draft(R.faculty_of(db, a.institution_id, subject_id=a.subject_id), _clip(f"Submission received: {a.title}", 200),
                 _clip(f"{student} submitted attempt {s.attempt}{late}.", 240), "assignment", a.id, f"submission:{s.id}")


def _submission_graded(db, ev) -> Draft | None:
    g = db.get(SubmissionGrade, ev.ref_id)
    if g is None:
        return None
    s = db.get(Submission, g.submission_id)
    a = db.get(Assignment, s.assignment_id)
    student = db.scalar(select(Membership).where(Membership.id == s.student_membership_id))
    return Draft([R.Recipient(student.user_id, student.id)], _clip(f"Graded: {a.title}", 200),
                 f"{float(g.marks_awarded):g} / {float(a.max_marks):g}" + (" with feedback." if g.feedback else "."), "assignment", a.id, f"grade:{g.id}")


def _session(db, ev) -> Draft | None:
    s = db.get(ClassSession, ev.ref_id)
    if s is None:
        return None
    from app.models import FacultyAssignment

    fa = db.get(FacultyAssignment, s.faculty_assignment_id)
    code = db.scalar(select(Subject.code).where(Subject.id == s.subject_id))
    people = R.students_of_course(db, s.institution_id, s.course_id, year=fa.academic_year, period=fa.academic_period)
    teacher = db.scalar(select(Membership).where(Membership.id == s.faculty_membership_id))
    people.append(R.Recipient(teacher.user_id, teacher.id))
    when = _local(db, s.institution_id, s.start_at)
    if ev.kind == NotificationKind.session_cancelled:
        return Draft(people, f"Cancelled: {code} class on {when}", "This class will not take place.", "session", s.id, f"session:{ev.id}", s.end_at)
    return Draft(people, f"Timetable change: {code}", f"Now {when}.", "session", s.id, f"session:{ev.id}", s.end_at)


def _community_thread(db, ev) -> Draft | None:
    t = db.get(DiscussionThread, ev.ref_id)
    if t is None or t.removed_at:
        return None
    c = db.get(Community, t.community_id)
    author = db.scalar(select(User.full_name).join(Membership, Membership.user_id == User.id).where(Membership.id == t.author_membership_id))
    return Draft(R.community_members(db, c), _clip(f"New in {c.name}: {t.title}", 200), _clip(f"Started by {author}.", 240), "thread", t.id, f"thread:{t.id}")


def _community_reply(db, ev) -> Draft | None:
    r = db.get(DiscussionReply, ev.ref_id)
    if r is None or r.removed_at:
        return None
    t = db.get(DiscussionThread, r.thread_id)
    c = db.get(Community, t.community_id)
    participants = {t.author_membership_id} | set(db.scalars(select(DiscussionReply.author_membership_id).where(DiscussionReply.thread_id == t.id)))
    rows = db.execute(select(Membership.id, Membership.user_id).where(Membership.id.in_(participants)))
    candidates = [R.Recipient(u, m) for m, u in rows]
    author = db.scalar(select(User.full_name).join(Membership, Membership.user_id == User.id).where(Membership.id == r.author_membership_id))
    # Only participants who can still see the community (e.g. not withdrawn).
    return Draft(R.only_members_of(candidates, R.community_members(db, c)), _clip(f"New reply: {t.title}", 200),
                 _clip(f"{author}: {r.body}", 240), "thread", t.id, f"reply:{r.id}")


def _membership(db, ev) -> Draft | None:
    m = db.get(Membership, ev.ref_id)
    if m is None:
        return None
    p = ev.payload or {}
    parts = []
    if "role" in p:
        parts.append(f"Your role is now {p['role'].replace('_', ' ')}.")
    if p.get("status") == "active":
        parts.append("Your membership was reactivated.")
    return Draft([R.Recipient(m.user_id, m.id)], "Your membership changed", " ".join(parts) or "Your membership was updated.",
                 None, None, f"membership:{ev.id}") if parts else None


BUILDERS = {
    NotificationKind.announcement_published: _announcement,
    NotificationKind.assignment_published: _assignment_published,
    NotificationKind.submission_received: _submission_received,
    NotificationKind.submission_graded: _submission_graded,
    NotificationKind.session_changed: _session,
    NotificationKind.session_cancelled: _session,
    NotificationKind.community_thread: _community_thread,
    NotificationKind.community_reply: _community_reply,
    NotificationKind.membership_changed: _membership,
}


# ---- Delivery ----------------------------------------------------------------------------


def deliver(db: Session, institution_id: uuid.UUID, kind: NotificationKind, draft: Draft, *, exclude_user: uuid.UUID | None = None) -> int:
    """Insert notifications for draft recipients who want this category.
    Duplicate (recipient, dedupe key) pairs are ignored."""
    users = {r.user_id for r in draft.recipients if r.user_id != exclude_user}
    category = CATEGORY[kind]
    if category and users:
        opted_out = set(db.scalars(select(NotificationPreference.user_id).where(
            NotificationPreference.institution_id == institution_id, NotificationPreference.user_id.in_(users),
            getattr(NotificationPreference, category).is_(False),
        )))
        users -= opted_out
    if not users:
        return 0
    # ON CONFLICT must see the conflicting row, and notifications are readable
    # only by their owner under RLS, so each row is written in its recipient's
    # user context (transaction-local), then the context is reset.
    sent = 0
    try:
        for u in sorted(users):
            set_db_context(db, tenant_id=institution_id, user_id=u)
            row = dict(institution_id=institution_id, user_id=u, kind=kind, title=draft.title, message=draft.message, ref_kind=draft.ref_kind,
                       ref_id=draft.ref_id, dedupe_key=draft.dedupe, expires_at=draft.expires_at)
            stmt = insert(Notification).values(row).on_conflict_do_nothing(constraint="uq_notifications_dedupe").returning(Notification.id)
            sent += db.execute(stmt).first() is not None
    finally:
        set_db_context(db, tenant_id=institution_id)
    return sent


def process_event(event_id: uuid.UUID, institution_id: uuid.UUID) -> None:
    with session_factory()() as db:
        set_db_context(db, tenant_id=institution_id)
        try:
            ev = db.scalar(select(NotificationEvent).where(NotificationEvent.id == event_id, NotificationEvent.processed_at.is_(None))
                           .with_for_update(skip_locked=True))
            if ev is None:
                return  # already handled (or being handled by another worker)
            draft = BUILDERS[ev.kind](db, ev)
            if draft is not None:
                deliver(db, institution_id, ev.kind, draft, exclude_user=ev.actor_user_id)
            ev.processed_at = utcnow()
            db.commit()
        except Exception as exc:  # noqa: BLE001 - must never break the request path
            db.rollback()
            log.warning("notification event %s failed: %s", event_id, type(exc).__name__)
            try:
                set_db_context(db, tenant_id=institution_id)
                ev = db.get(NotificationEvent, event_id)
                if ev is not None:
                    ev.attempts += 1
                    ev.last_error = type(exc).__name__[:120]
                    if ev.attempts >= MAX_ATTEMPTS:
                        ev.processed_at = utcnow()  # give up; stays on record with its error
                    db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()

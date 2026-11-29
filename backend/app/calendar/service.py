"""Unified academic calendar (M7.3), derived on read; nothing is copied.

Sources and who sees them (the same rules as their own pages):
  class         timetable sessions: the member's own (taught, or attended via
                an active enrolment for the session's year/period); admins see
                the whole institution. Cancelled sessions stay, marked.
  deadline      published assignments' due_at: students via active enrolment
                (once available), faculty for subjects they teach, admins all.
  announcement  published *important/urgent* announcements addressed to the
                member, shown as all-day items on their local publication date.
Each source record yields exactly one event with a stable uid, so events are
never duplicated across sources or refreshes.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.errors import ApiError, forbidden
from app.core.security import utcnow
from app.models import (
    Announcement,
    AnnouncementPriority,
    Assignment,
    ClassSession,
    Course,
    PublicationStatus,
    SessionStatus,
    Subject,
)
from app.schemas.calendar import CalendarEvent, CalendarOut, EventKind, EventRef
from app.services.academic import access
from app.services.academic import announcements as ann
from app.services.academic import coursework as cw
from app.services.academic import timetable as tt

KINDS: tuple[EventKind, ...] = ("class", "deadline", "announcement")
MAX_RANGE_DAYS = 366
HIGHLIGHTED = (AnnouncementPriority.important, AnnouncementPriority.urgent)


@dataclass
class Query:
    start: date
    end: date  # exclusive
    kinds: tuple[EventKind, ...] = KINDS
    subject_id: uuid.UUID | None = None
    course_id: uuid.UUID | None = None
    scope: str = "personal"


def _ref(x) -> EventRef | None:
    return EventRef(id=x.id, code=x.code, name=x.name) if x is not None else None


def uid(kind: str, source_id: uuid.UUID) -> str:
    return f"{kind}-{source_id}@opencampus"


def window(zone: ZoneInfo, start: date, end: date) -> tuple[datetime, datetime]:
    """Local midnight to local midnight (DST-safe: built from wall-clock dates)."""
    return datetime.combine(start, time.min, tzinfo=zone), datetime.combine(end, time.min, tzinfo=zone)


def _filters(q: Query, course_col, subject_col) -> list:
    out = []
    if q.course_id is not None:
        out.append(course_col == q.course_id)
    if q.subject_id is not None:
        out.append(subject_col == q.subject_id)
    return out


def _classes(db: Session, tenant: TenantContext, q: Query, lo: datetime, hi: datetime, zone: ZoneInfo) -> Iterable[CalendarEvent]:
    query = tt._session_base(tenant.institution_id).where(ClassSession.start_at < hi, ClassSession.end_at > lo,
                                                          *_filters(q, ClassSession.course_id, ClassSession.subject_id))
    if not access.is_admin(tenant):
        query = query.where(tt._personal_condition(tenant.membership.id))
    for s, _fa, course, subject, _tid, teacher, room in db.execute(query.order_by(ClassSession.start_at, ClassSession.id)):
        where = ", ".join(x for x in (room.name, room.building) if x) if room else None
        yield CalendarEvent(
            uid=uid("class", s.id), kind="class", source_id=s.id, title=f"{subject.code} · {subject.name}",
            starts_at=s.start_at, ends_at=s.end_at, all_day=False, local_date=s.start_at.astimezone(zone).date(),
            status="cancelled" if s.status == SessionStatus.cancelled else "scheduled",
            subject=_ref(subject), course=_ref(course), location=where, detail=f"Taught by {teacher}", link="/timetable", updated_at=s.updated_at,
        )


def _deadlines(db: Session, tenant: TenantContext, q: Query, lo: datetime, hi: datetime, zone: ZoneInfo) -> Iterable[CalendarEvent]:
    now = utcnow()
    query = cw._base(tenant.institution_id).where(Assignment.status == PublicationStatus.published, Assignment.due_at >= lo, Assignment.due_at < hi,
                                                  *_filters(q, Assignment.course_id, Assignment.subject_id))
    query = cw._visible(query, tenant, now)
    for a, course, subject, _aid, _author in db.execute(query.order_by(Assignment.due_at, Assignment.id)):
        yield CalendarEvent(
            uid=uid("deadline", a.id), kind="deadline", source_id=a.id, title=f"Due: {a.title}", starts_at=a.due_at, ends_at=a.due_at,
            all_day=False, local_date=a.due_at.astimezone(zone).date(), status="scheduled", subject=_ref(subject), course=_ref(course),
            location=None, detail=f"{subject.code} · max {float(a.max_marks):g} marks", link=f"/assignments?id={a.id}", updated_at=a.updated_at,
        )


def _announcements(db: Session, tenant: TenantContext, q: Query, lo: datetime, hi: datetime, zone: ZoneInfo) -> Iterable[CalendarEvent]:
    now = utcnow()
    query = (
        select(Announcement, Course, Subject)
        .outerjoin(Course, and_(Course.institution_id == Announcement.institution_id, Course.id == Announcement.course_id))
        .outerjoin(Subject, and_(Subject.institution_id == Announcement.institution_id, Subject.id == Announcement.subject_id))
        .where(Announcement.institution_id == tenant.institution_id, ann._live(now, include_expired=True), ann._audience_condition(tenant),
               Announcement.priority.in_(HIGHLIGHTED), Announcement.published_at >= lo, Announcement.published_at < hi,
               *_filters(q, Announcement.course_id, Announcement.subject_id))
        .order_by(Announcement.published_at, Announcement.id)
    )
    for a, course, subject in db.execute(query):
        local = a.published_at.astimezone(zone).date()
        yield CalendarEvent(
            uid=uid("announcement", a.id), kind="announcement", source_id=a.id, title=a.title, starts_at=a.published_at, ends_at=a.published_at,
            all_day=True, local_date=local, status="scheduled", subject=_ref(subject), course=_ref(course), location=None,
            detail=a.priority.value.capitalize(), link="/announcements", updated_at=a.updated_at,
        )


SOURCES = {"class": _classes, "deadline": _deadlines, "announcement": _announcements}


def validate(q: Query, tenant: TenantContext) -> None:
    if q.end <= q.start:
        raise ApiError(422, "invalid_range", "The end date must be after the start date")
    if (q.end - q.start).days > MAX_RANGE_DAYS:
        raise ApiError(422, "range_too_long", f"A calendar range can span at most {MAX_RANGE_DAYS} days")
    if q.scope == "institution" and not access.is_admin(tenant):
        raise forbidden("insufficient_role", "Only administrators can view the institution-wide calendar")


def events(db: Session, tenant: TenantContext, q: Query) -> CalendarOut:
    validate(q, tenant)
    zone = tt.institution_zone(tenant.institution)
    lo, hi = window(zone, q.start, q.end)
    seen: dict[str, CalendarEvent] = {}
    for kind in KINDS:
        if kind in q.kinds:
            for e in SOURCES[kind](db, tenant, q, lo, hi, zone):
                seen.setdefault(e.uid, e)  # one event per source record
    ordered = sorted(seen.values(), key=lambda e: (e.local_date if e.all_day else e.starts_at.astimezone(zone).date(), not e.all_day, e.starts_at, e.uid))
    return CalendarOut(timezone=zone.key, scope="institution" if access.is_admin(tenant) else "personal", range_start=q.start, range_end=q.end, events=ordered)


def default_feed_range(zone: ZoneInfo) -> tuple[date, date]:
    today = datetime.now(zone).date()
    return today - timedelta(days=30), today + timedelta(days=180)

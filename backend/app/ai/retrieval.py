"""Permission-scoped academic retrieval (M6.2).

1. Scope: the caller's role and grants (enrolment / teaching assignment).
2. Sources: published learning resources, published assignments,
   announcements addressed to the caller, subjects in scope, and upcoming
   classes. Every source query reuses the SAME visibility condition as the
   corresponding academic API, so retrieval can never see more than the
   member could open themselves. Drafts, archived content, submissions and
   other people's records are never candidates.
3. Ranking: PostgreSQL full-text search (english configuration, OR of the
   query's meaningful words, ts_rank_cd), plus "digests" for intents such
   as upcoming deadlines or this week's classes. No external vector store:
   pgvector is not in the supported PostgreSQL image, and full-text search
   is enough at college scale. GIN indexes back the document expressions.
4. Each record keeps a reference (kind, id, title, subject) so answers can
   cite it and the UI can link to it.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import Text, and_, cast, func, literal_column, select
from sqlalchemy.dialects.postgresql import TSQUERY, TSVECTOR
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.security import utcnow
from app.models import (
    AcademicStatus,
    Announcement,
    Assignment,
    ClassSession,
    Course,
    LearningResource,
    MembershipRole,
    PublicationStatus,
    SessionStatus,
    Subject,
)
from app.services.academic import access
from app.services.academic import announcements as ann_service
from app.services.academic import coursework as cw_service
from app.services.academic import resources as res_service
from app.services.academic import timetable as tt_service

# Document expressions. Keep in sync with the GIN indexes in 0013.
RESOURCE_DOC = "to_tsvector('english'::regconfig, coalesce(learning_resources.title, '') || ' ' || coalesce(learning_resources.topic, '') || ' ' || coalesce(learning_resources.description, '') || ' ' || coalesce(learning_resources.body, ''))"
ASSIGNMENT_DOC = "to_tsvector('english'::regconfig, coalesce(assignments.title, '') || ' ' || coalesce(assignments.instructions, ''))"
ANNOUNCEMENT_DOC = "to_tsvector('english'::regconfig, coalesce(announcements.title, '') || ' ' || coalesce(announcements.body, ''))"
SUBJECT_DOC = "to_tsvector('english'::regconfig, coalesce(subjects.code, '') || ' ' || coalesce(subjects.name, '') || ' ' || coalesce(subjects.description, ''))"

MAX_QUERY = 300
EXCERPT = 1200

# Words that express what kind of thing is wanted, not what it is about.
INTENT_WORDS = {
    "assignments": {"assignment", "assignments", "deadline", "deadlines", "due", "homework", "coursework", "submit", "submission"},
    "announcements": {"announce", "announced", "announcement", "announcements", "news", "notice", "notices", "said"},
    "classes": {"class", "classes", "timetable", "schedule", "lecture", "lectures", "lab", "labs", "session", "sessions", "tomorrow", "today", "week"},
    "resources": {"notes", "note", "resource", "resources", "material", "materials", "reading", "readings", "slides", "summarise", "summarize", "summary"},
}
FILLER = {"find", "show", "what", "whats", "my", "me", "the", "about", "for", "upcoming", "next", "current", "recent", "recently",
          "did", "do", "does", "any", "all", "list", "give", "please", "faculty", "teacher", "teachers", "subject", "subjects", "is", "are"}


@dataclass
class Record:
    kind: str  # resource | assignment | announcement | subject | session
    id: uuid.UUID
    title: str
    text: str  # untrusted content shown to the model
    subject: str | None = None
    subject_id: uuid.UUID | None = None
    detail: str | None = None
    rank: float = 0.0
    tag: str = ""


@dataclass
class Retrieval:
    query: str
    intents: set[str] = field(default_factory=set)
    records: list[Record] = field(default_factory=list)


def _words(query: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 1]


def _intents(words: list[str]) -> set[str]:
    return {name for name, vocab in INTENT_WORDS.items() if vocab & set(words)}


def _topic_terms(words: list[str]) -> list[str]:
    noise = FILLER.union(*INTENT_WORDS.values())
    return [w for w in words if w not in noise]


def _or_query(terms: list[str]):
    """OR of the topic words (recall), ranked by ts_rank_cd (precision)."""
    joined = " ".join(terms)
    return cast(func.replace(cast(func.plainto_tsquery("english", joined), Text), "&", "|"), TSQUERY)


def _excerpt(*parts: str | None) -> str:
    joined = "\n".join(p.strip() for p in parts if p and p.strip())
    return joined if len(joined) <= EXCERPT else joined[:EXCERPT].rsplit(" ", 1)[0] + " …"


def _subject_label(code: str, name: str) -> str:
    return f"{code} {name}"


# ---- Scoped source queries -------------------------------------------------------


def _resource_scope(tenant: TenantContext):
    q = res_service._base(tenant.institution_id).where(LearningResource.status == PublicationStatus.published)
    return res_service._visible(q, tenant)


def _assignment_scope(tenant: TenantContext, now):
    q = cw_service._base(tenant.institution_id).where(Assignment.status == PublicationStatus.published)
    return cw_service._visible(q, tenant, now)


def _announcement_scope(tenant: TenantContext, now):
    return ann_service._base(tenant.institution_id).where(ann_service._live(now, include_expired=False), ann_service._audience_condition(tenant))


def _subject_scope(tenant: TenantContext):
    q = (
        select(Subject, Course)
        .join(Course, and_(Course.institution_id == Subject.institution_id, Course.id == Subject.course_id))
        .where(Subject.institution_id == tenant.institution_id, Subject.status == AcademicStatus.active, Course.status == AcademicStatus.active)
    )
    me = tenant.membership.id
    if tenant.role == MembershipRole.student:
        return q.where(access.enrolled_in_course(me, Subject.institution_id, Subject.course_id))
    if tenant.role == MembershipRole.faculty:
        return q.where(access.teaches_subject(me, Subject.institution_id, Subject.id))
    return q


def _resource_record(row, rank=0.0) -> Record:
    r, _course, subject, _author_id, author = row
    content = r.body if r.resource_type.value == "note" else f"Link: {r.external_url}"
    return Record("resource", r.id, r.title, _excerpt(r.description, content), _subject_label(subject.code, subject.name), subject.id,
                  f"{r.resource_type.value}{' · ' + r.topic if r.topic else ''}", rank)


def _assignment_record(row, now, rank=0.0) -> Record:
    a, _course, subject, _author_id, _author = row
    state = cw_service.window(a, now)
    meta = f"Due {a.due_at.isoformat()} · {float(a.max_marks):g} marks · submissions {state.replace('_', ' ')}"
    return Record("assignment", a.id, a.title, _excerpt(meta, a.instructions), _subject_label(subject.code, subject.name), subject.id,
                  f"due {a.due_at.date().isoformat()}", rank)


def _announcement_record(row, rank=0.0) -> Record:
    a, course, subject, _author_id, author = row
    target = _subject_label(subject.code, subject.name) if subject else (course.code if course else "Institution-wide")
    return Record("announcement", a.id, a.title, _excerpt(f"Published {a.published_at.date().isoformat()} by {author} · {a.priority.value} · for {target}", a.body),
                  target, subject.id if subject else None, f"{a.published_at.date().isoformat()}", rank)


def _doc(expression: str):
    return literal_column(expression, type_=TSVECTOR)


def _search(db: Session, tenant: TenantContext, terms: list[str], now, limit: int) -> list[Record]:
    if not terms:
        return []
    tsq = _or_query(terms)
    out: list[Record] = []
    for doc, scope, build in (
        (RESOURCE_DOC, _resource_scope(tenant), lambda row, rank: _resource_record(row, rank)),
        (ASSIGNMENT_DOC, _assignment_scope(tenant, now), lambda row, rank: _assignment_record(row, now, rank)),
        (ANNOUNCEMENT_DOC, _announcement_scope(tenant, now), lambda row, rank: _announcement_record(row, rank)),
    ):
        rank = func.ts_rank_cd(_doc(doc), tsq)
        rows = db.execute(scope.add_columns(rank.label("rank")).where(_doc(doc).bool_op("@@")(tsq)).order_by(rank.desc()).limit(limit))
        for row in rows:
            out.append(build(tuple(row)[:-1], float(row.rank)))
    rank = func.ts_rank_cd(_doc(SUBJECT_DOC), tsq)
    for subject, course, r in db.execute(_subject_scope(tenant).add_columns(rank.label("rank")).where(_doc(SUBJECT_DOC).bool_op("@@")(tsq)).order_by(rank.desc()).limit(4)):
        out.append(Record("subject", subject.id, _subject_label(subject.code, subject.name),
                          _excerpt(f"Course {course.code} {course.name} · semester {subject.semester} · {float(subject.credits):g} credits", subject.description),
                          _subject_label(subject.code, subject.name), subject.id, f"semester {subject.semester}", float(r) + 0.05))
    return out


def _subject_ids_named(db: Session, tenant: TenantContext, words: list[str]) -> set[uuid.UUID]:
    """Subjects in scope that the question names by code or by a name word."""
    hits = set()
    wanted = set(words)
    for subject, _course in db.execute(_subject_scope(tenant)):
        name_words = {w for w in re.findall(r"[a-z0-9]+", subject.name.lower()) if len(w) > 2}
        if subject.code.lower() in wanted or (name_words and name_words & wanted - FILLER):
            hits.add(subject.id)
    return hits


def _digests(db: Session, tenant: TenantContext, intents: set[str], subjects: set[uuid.UUID], now, *, has_topic: bool) -> list[Record]:
    out: list[Record] = []
    if "assignments" in intents:
        q = _assignment_scope(tenant, now).where(Assignment.due_at > now - timedelta(days=7))
        if subjects:
            q = q.where(Assignment.subject_id.in_(subjects))
        out += [_assignment_record(row, now, 0.9) for row in db.execute(q.order_by(Assignment.due_at).limit(6))]
    if "announcements" in intents:
        q = _announcement_scope(tenant, now)
        if subjects:
            q = q.where(Announcement.subject_id.in_(subjects) | Announcement.subject_id.is_(None))
        out += [_announcement_record(row, 0.8) for row in db.execute(q.order_by(Announcement.published_at.desc()).limit(5))]
    if "classes" in intents:
        zone = tt_service.institution_zone(tenant.institution)
        q = tt_service._session_base(tenant.institution_id).where(
            tt_service._personal_condition(tenant.membership.id),
            ClassSession.status == SessionStatus.scheduled,
            ClassSession.end_at > now,
            ClassSession.start_at < now + timedelta(days=8),
        )
        if subjects:
            q = q.where(ClassSession.subject_id.in_(subjects))
        for row in db.execute(q.order_by(ClassSession.start_at).limit(10)):
            s, _a, _course, subject, _tid, teacher, room = row
            local = s.start_at.astimezone(zone)
            end = s.end_at.astimezone(zone)
            where = f"{room.name}{', ' + room.building if room.building else ''}" if room else "room to be confirmed"
            out.append(Record("session", s.id, f"{subject.code} class {local:%a %d %b %H:%M}",
                              f"{local:%A %d %B %Y %H:%M}–{end:%H:%M} ({zone.key}) · {where} · taught by {teacher}",
                              _subject_label(subject.code, subject.name), subject.id, f"{local:%a %d %b %H:%M}", 0.85))
    # Recent materials: for a named subject, or for a bare "my notes" with no
    # topic words (a topical question is answered by full-text matches).
    if "resources" in intents and (subjects or not has_topic):
        q = _resource_scope(tenant)
        if subjects:
            q = q.where(LearningResource.subject_id.in_(subjects))
        out += [_resource_record(row, 0.75 if subjects else 0.6) for row in db.execute(q.order_by(LearningResource.published_at.desc()).limit(6))]
    return out


def retrieve(db: Session, tenant: TenantContext, query: str, *, limit: int = 8) -> Retrieval:
    query = " ".join(query.split())[:MAX_QUERY]
    words = _words(query)
    intents = _intents(words)
    now = utcnow()
    subjects = _subject_ids_named(db, tenant, words)
    topic = _topic_terms(words)
    candidates = _digests(db, tenant, intents, subjects, now, has_topic=bool(topic)) + _search(db, tenant, topic, now, limit)
    seen: set[tuple[str, uuid.UUID]] = set()
    unique: list[Record] = []
    for rec in sorted(candidates, key=lambda r: -r.rank):
        key = (rec.kind, rec.id)
        if key not in seen:
            seen.add(key)
            unique.append(rec)
    records = unique[:limit]
    for i, rec in enumerate(records, start=1):
        rec.tag = f"S{i}"
    return Retrieval(query=query, intents=intents, records=records)

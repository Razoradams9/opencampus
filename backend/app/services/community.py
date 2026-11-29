"""Communities and discussions (M7.1).

Who sees a community (service layer, on top of tenant RLS):
  institution  every active member
  course       students actively enrolled in the course, faculty with an
               active assignment in it, college admins
  subject      students enrolled in the subject's course, faculty teaching
               the subject, college admins
Who moderates: college admins (all), faculty for subject communities of
subjects they teach. Faculty gain nothing institution-wide.
Who posts: anyone who can see an ACTIVE community; replies need the thread
to be open (not locked, archived or removed).
Authors always come from the session; nobody edits someone else's words.
Moderators remove (soft), they never rewrite.
"""

import uuid

from sqlalchemy import and_, false, func, or_, select, true
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import Settings
from app.core.errors import forbidden
from app.core.security import utcnow
from app.models import (
    AcademicStatus,
    Community,
    CommunityKind,
    CommunityStatus,
    Course,
    DiscussionReply,
    DiscussionThread,
    Membership,
    MembershipRole,
    NotificationKind,
    Subject,
    User,
)
from app.schemas.academic import CourseRef
from app.schemas.community import (
    AuthorRef,
    CommunityCreate,
    CommunityOut,
    CommunityUpdate,
    ReplyOut,
    SubjectBrief,
    ThreadDetail,
    ThreadOut,
    ThreadUpdate,
)
from app.notifications.events import emit
from app.services.academic import access
from app.services.academic.common import conflict, not_found
from app.services.rate_limit import get_rate_limiter


# ---- Access rules ---------------------------------------------------------------


def visible_condition(tenant: TenantContext):
    if access.is_admin(tenant):
        return true()
    me, inst = tenant.membership.id, Community.institution_id
    if tenant.role == MembershipRole.student:
        return or_(
            Community.kind == CommunityKind.institution,
            and_(Community.kind.in_((CommunityKind.course, CommunityKind.subject)), access.enrolled_in_course(me, inst, Community.course_id)),
        )
    if tenant.role == MembershipRole.faculty:
        return or_(
            Community.kind == CommunityKind.institution,
            and_(Community.kind == CommunityKind.course, access.teaches_in_course(me, inst, Community.course_id)),
            and_(Community.kind == CommunityKind.subject, access.teaches_subject(me, inst, Community.subject_id)),
        )
    return false()


def moderate_condition(tenant: TenantContext):
    if access.is_admin(tenant):
        return true()
    if tenant.role == MembershipRole.faculty:
        return and_(Community.kind == CommunityKind.subject,
                    access.teaches_subject(tenant.membership.id, Community.institution_id, Community.subject_id))
    return false()


def _community(db: Session, tenant: TenantContext, community_id: uuid.UUID, *, lock: bool = False) -> tuple[Community, bool]:
    query = select(Community, moderate_condition(tenant).label("mod")).where(
        Community.institution_id == tenant.institution_id, Community.id == community_id, visible_condition(tenant)
    )
    row = db.execute(query.with_for_update(of=Community) if lock else query).one_or_none()
    if row is None:
        raise not_found("community", "Community")
    return row[0], bool(row[1])


def _rate_limit(settings: Settings, tenant: TenantContext) -> None:
    limiter = get_rate_limiter(settings)
    limiter.hit(limiter.buckets(settings.rl_community_post, f"{tenant.institution_id}:{tenant.membership.id}"))


# ---- Output ---------------------------------------------------------------------------


def _community_out(db: Session, tenant: TenantContext, c: Community, can_moderate: bool) -> CommunityOut:
    course = db.get(Course, c.course_id) if c.course_id else None
    subject = db.get(Subject, c.subject_id) if c.subject_id else None
    count, last = db.execute(
        select(func.count(), func.max(DiscussionThread.last_activity_at)).where(
            DiscussionThread.institution_id == c.institution_id, DiscussionThread.community_id == c.id,
            DiscussionThread.removed_at.is_(None), DiscussionThread.archived.is_(False),
        )
    ).one()
    return CommunityOut(
        id=c.id, name=c.name, description=c.description, kind=c.kind,
        course=CourseRef(id=course.id, name=course.name, code=course.code, status=course.status) if course else None,
        subject=SubjectBrief(id=subject.id, code=subject.code, name=subject.name) if subject else None,
        status=c.status, thread_count=count, last_activity_at=last, can_moderate=can_moderate,
        can_post=c.status == CommunityStatus.active, created_at=c.created_at, updated_at=c.updated_at,
    )


def _authors(db: Session, institution_id: uuid.UUID, ids) -> dict[uuid.UUID, AuthorRef]:
    if not ids:
        return {}
    rows = db.execute(
        select(Membership.id, User.full_name, Membership.role)
        .join(User, User.id == Membership.user_id)
        .where(Membership.institution_id == institution_id, Membership.id.in_(ids))
    )
    return {mid: AuthorRef(membership_id=mid, full_name=name, role=role) for mid, name, role in rows}


def _reply_counts(db: Session, institution_id, thread_ids) -> dict:
    if not thread_ids:
        return {}
    return dict(db.execute(
        select(DiscussionReply.thread_id, func.count())
        .where(DiscussionReply.institution_id == institution_id, DiscussionReply.thread_id.in_(thread_ids), DiscussionReply.removed_at.is_(None))
        .group_by(DiscussionReply.thread_id)
    ).all())


def _thread_out(t: DiscussionThread, author: AuthorRef, replies: int, me: uuid.UUID) -> ThreadOut:
    removed = t.removed_at is not None
    return ThreadOut(
        id=t.id, community_id=t.community_id, title=None if removed else t.title, body=None if removed else t.body,
        author=author, pinned=t.pinned, locked=t.locked, archived=t.archived, removed=removed, edited_at=t.edited_at,
        reply_count=replies, last_activity_at=t.last_activity_at, created_at=t.created_at, is_author=t.author_membership_id == me,
    )


def _reply_out(r: DiscussionReply, author: AuthorRef, me: uuid.UUID) -> ReplyOut:
    removed = r.removed_at is not None
    return ReplyOut(
        id=r.id, thread_id=r.thread_id, body=None if removed else r.body, author=author, removed=removed,
        removed_by_moderator=removed and r.removed_by_membership_id != r.author_membership_id,
        edited_at=r.edited_at, created_at=r.created_at, is_author=r.author_membership_id == me,
    )


# ---- Communities ---------------------------------------------------------------------


def list_communities(db: Session, tenant: TenantContext, include_archived: bool) -> list[CommunityOut]:
    query = select(Community, moderate_condition(tenant).label("mod")).where(
        Community.institution_id == tenant.institution_id, visible_condition(tenant)
    )
    if not include_archived:
        query = query.where(Community.status != CommunityStatus.archived)
    rows = db.execute(query.order_by(Community.kind, Community.name, Community.id))
    return [_community_out(db, tenant, c, bool(mod)) for c, mod in rows]


def get_community(db: Session, tenant: TenantContext, community_id: uuid.UUID) -> CommunityOut:
    c, mod = _community(db, tenant, community_id)
    return _community_out(db, tenant, c, mod)


def create_community(db: Session, tenant: TenantContext, data: CommunityCreate) -> CommunityOut:
    course_id = subject_id = None
    if data.kind == CommunityKind.institution or data.kind == CommunityKind.course:
        if not access.is_admin(tenant):
            raise forbidden("not_permitted", "Only administrators create institution and course communities")
        if data.kind == CommunityKind.course:
            course = db.scalar(select(Course).where(Course.institution_id == tenant.institution_id, Course.id == data.course_id))
            if course is None:
                raise not_found("course", "Course")
            if course.status != AcademicStatus.active:
                raise conflict("course_archived", "The course is archived")
            course_id = course.id
    else:
        subject, course = access.subject_with_course(db, tenant.institution_id, data.subject_id)
        if not access.can_manage_subject(db, tenant, subject.id):
            raise forbidden("not_permitted", "You can create communities only for subjects you teach")
        if subject.status != AcademicStatus.active or course.status != AcademicStatus.active:
            raise conflict("subject_archived", "The subject or its course is archived")
        course_id, subject_id = course.id, subject.id
    c = Community(institution_id=tenant.institution_id, name=data.name, description=data.description, kind=data.kind,
                  course_id=course_id, subject_id=subject_id, created_by_membership_id=tenant.membership.id)
    db.add(c)
    db.flush()
    db.commit()
    return get_community(db, tenant, c.id)


def _moderated(db: Session, tenant: TenantContext, community_id: uuid.UUID) -> Community:
    c, mod = _community(db, tenant, community_id, lock=True)
    if not mod:
        raise forbidden("not_moderator", "You cannot moderate this community")
    return c


def update_community(db: Session, tenant: TenantContext, community_id: uuid.UUID, data: CommunityUpdate) -> CommunityOut:
    c = _moderated(db, tenant, community_id)
    if c.status == CommunityStatus.archived:
        raise conflict("community_archived", "Archived communities are read-only")
    for k, v in data.changes().items():
        setattr(c, k, v)
    db.flush()
    db.commit()
    return get_community(db, tenant, c.id)


def set_community_status(db: Session, tenant: TenantContext, community_id: uuid.UUID, status: CommunityStatus) -> CommunityOut:
    c = _moderated(db, tenant, community_id)
    c.status = status
    db.flush()
    db.commit()
    return get_community(db, tenant, c.id)


# ---- Threads -------------------------------------------------------------------------


def list_threads(db: Session, tenant: TenantContext, community_id: uuid.UUID, include_archived: bool, *, limit: int, offset: int) -> list[ThreadOut]:
    c, mod = _community(db, tenant, community_id)
    query = select(DiscussionThread).where(DiscussionThread.institution_id == tenant.institution_id, DiscussionThread.community_id == c.id)
    if not (include_archived and mod):
        query = query.where(DiscussionThread.archived.is_(False))
    threads = list(db.scalars(query.order_by(DiscussionThread.pinned.desc(), DiscussionThread.last_activity_at.desc(), DiscussionThread.id).limit(limit).offset(offset)))
    authors = _authors(db, tenant.institution_id, {t.author_membership_id for t in threads})
    counts = _reply_counts(db, tenant.institution_id, [t.id for t in threads])
    return [_thread_out(t, authors[t.author_membership_id], counts.get(t.id, 0), tenant.membership.id) for t in threads]


def create_thread(db: Session, settings: Settings, tenant: TenantContext, community_id: uuid.UUID, title: str, body: str) -> ThreadDetail:
    c, _mod = _community(db, tenant, community_id, lock=True)
    if c.status != CommunityStatus.active:
        raise conflict(f"community_{c.status.value}", f"This community is {c.status.value}")
    _rate_limit(settings, tenant)
    t = DiscussionThread(institution_id=tenant.institution_id, community_id=c.id, author_membership_id=tenant.membership.id, title=title, body=body)
    db.add(t)
    db.flush()
    if tenant.role != MembershipRole.student:  # staff-started discussions are announced to members
        emit(db, tenant.institution_id, NotificationKind.community_thread, t.id, actor_user_id=tenant.user.id)
    db.commit()
    return get_thread(db, tenant, t.id)


def _thread(db: Session, tenant: TenantContext, thread_id: uuid.UUID, *, lock: bool = False) -> tuple[DiscussionThread, Community, bool]:
    query = select(DiscussionThread).where(DiscussionThread.institution_id == tenant.institution_id, DiscussionThread.id == thread_id)
    t = db.scalar(query.with_for_update() if lock else query)
    if t is None:
        raise not_found("thread", "Discussion")
    c, mod = _community(db, tenant, t.community_id)  # 404 unless the community is visible
    if t.archived and not mod:
        raise not_found("thread", "Discussion")
    return t, c, mod


def get_thread(db: Session, tenant: TenantContext, thread_id: uuid.UUID, *, limit: int = 500, offset: int = 0) -> ThreadDetail:
    t, c, mod = _thread(db, tenant, thread_id)
    replies = list(db.scalars(
        select(DiscussionReply).where(DiscussionReply.institution_id == tenant.institution_id, DiscussionReply.thread_id == t.id)
        .order_by(DiscussionReply.created_at, DiscussionReply.id).limit(limit).offset(offset)
    ))
    authors = _authors(db, tenant.institution_id, {t.author_membership_id, *(r.author_membership_id for r in replies)})
    me = tenant.membership.id
    base = _thread_out(t, authors[t.author_membership_id], sum(1 for r in replies if r.removed_at is None), me)
    return ThreadDetail(
        **base.model_dump(), community=_community_out(db, tenant, c, mod),
        replies=[_reply_out(r, authors[r.author_membership_id], me) for r in replies],
        can_reply=_open(t, c), can_moderate=mod,
    )


def _open(t: DiscussionThread, c: Community) -> bool:
    return c.status == CommunityStatus.active and not (t.locked or t.archived or t.removed_at)


def edit_thread(db: Session, tenant: TenantContext, thread_id: uuid.UUID, data: ThreadUpdate) -> ThreadDetail:
    t, c, _mod = _thread(db, tenant, thread_id, lock=True)
    if t.author_membership_id != tenant.membership.id:
        raise forbidden("not_author", "Only the author can edit this discussion")
    if not _open(t, c):
        raise conflict("thread_closed", "This discussion can no longer be edited")
    for k, v in data.changes().items():
        setattr(t, k, v)
    t.edited_at = utcnow()
    db.flush()
    db.commit()
    return get_thread(db, tenant, t.id)


def moderate_thread(db: Session, tenant: TenantContext, thread_id: uuid.UUID, action: str) -> ThreadDetail:
    t, c, mod = _thread(db, tenant, thread_id, lock=True)
    if not mod:
        raise forbidden("not_moderator", "You cannot moderate this community")
    if c.status == CommunityStatus.archived:
        raise conflict("community_archived", "Archived communities are read-only")
    field, value = {"pin": ("pinned", True), "unpin": ("pinned", False), "lock": ("locked", True), "unlock": ("locked", False),
                    "archive": ("archived", True), "unarchive": ("archived", False)}[action]
    setattr(t, field, value)
    db.flush()
    db.commit()
    return get_thread(db, tenant, t.id)


def remove_thread(db: Session, tenant: TenantContext, thread_id: uuid.UUID) -> ThreadDetail:
    t, c, mod = _thread(db, tenant, thread_id, lock=True)
    if t.author_membership_id != tenant.membership.id and not mod:
        raise forbidden("not_permitted", "Only the author or a moderator can remove this discussion")
    if c.status == CommunityStatus.archived:
        raise conflict("community_archived", "Archived communities are read-only")
    if t.removed_at is None:
        t.removed_at, t.removed_by_membership_id = utcnow(), tenant.membership.id
        db.flush()
        db.commit()
    return get_thread(db, tenant, t.id)


# ---- Replies --------------------------------------------------------------------------


def create_reply(db: Session, settings: Settings, tenant: TenantContext, thread_id: uuid.UUID, body: str) -> ReplyOut:
    t, c, _mod = _thread(db, tenant, thread_id, lock=True)
    if not _open(t, c):
        raise conflict("thread_closed", "This discussion is closed to replies")
    _rate_limit(settings, tenant)
    r = DiscussionReply(institution_id=tenant.institution_id, thread_id=t.id, author_membership_id=tenant.membership.id, body=body)
    db.add(r)
    t.last_activity_at = func.now()
    db.flush()
    emit(db, tenant.institution_id, NotificationKind.community_reply, r.id, actor_user_id=tenant.user.id)
    db.commit()
    return _reply_out(r, _authors(db, tenant.institution_id, {r.author_membership_id})[r.author_membership_id], tenant.membership.id)


def _reply(db: Session, tenant: TenantContext, reply_id: uuid.UUID) -> tuple[DiscussionReply, DiscussionThread, Community, bool]:
    r = db.scalar(select(DiscussionReply).where(DiscussionReply.institution_id == tenant.institution_id, DiscussionReply.id == reply_id).with_for_update())
    if r is None:
        raise not_found("reply", "Reply")
    t, c, mod = _thread(db, tenant, r.thread_id)
    return r, t, c, mod


def edit_reply(db: Session, tenant: TenantContext, reply_id: uuid.UUID, body: str) -> ReplyOut:
    r, t, c, _mod = _reply(db, tenant, reply_id)
    if r.author_membership_id != tenant.membership.id:
        raise forbidden("not_author", "Only the author can edit this reply")
    if r.removed_at is not None or not _open(t, c):
        raise conflict("thread_closed", "This reply can no longer be edited")
    r.body, r.edited_at = body, utcnow()
    db.flush()
    db.commit()
    return _reply_out(r, _authors(db, tenant.institution_id, {r.author_membership_id})[r.author_membership_id], tenant.membership.id)


def remove_reply(db: Session, tenant: TenantContext, reply_id: uuid.UUID) -> ReplyOut:
    r, _t, c, mod = _reply(db, tenant, reply_id)
    if r.author_membership_id != tenant.membership.id and not mod:
        raise forbidden("not_permitted", "Only the author or a moderator can remove this reply")
    if c.status == CommunityStatus.archived:
        raise conflict("community_archived", "Archived communities are read-only")
    if r.removed_at is None:
        r.removed_at, r.removed_by_membership_id = utcnow(), tenant.membership.id
        db.flush()
        db.commit()
    return _reply_out(r, _authors(db, tenant.institution_id, {r.author_membership_id})[r.author_membership_id], tenant.membership.id)



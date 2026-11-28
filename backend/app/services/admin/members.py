"""Member management for college admins (M5.2).

Rules (unchanged from M2, now with history):
  * admins change members between student and faculty, and suspend or
    reactivate them;
  * nobody changes their own membership;
  * college_admin memberships are managed by platform operators only;
  * platform-admin status is a user flag set by the CLI, never by the API.
Suspension takes effect on the member's next request: get_tenant re-reads
the membership status every time.
"""

import uuid

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.api.deps import TenantContext
from app.models import (
    Course,
    Enrolment,
    FacultyAssignment,
    Membership,
    MembershipEvent,
    MembershipRole,
    MembershipStatus,
    Subject,
    User,
)
from app.schemas.admin import MemberChange, MemberDetail, MemberEnrolment, MemberEvent, MemberSummary, MemberTeaching
from app.schemas.institution import MemberUpdate
from app.services import institutions
from app.services.academic.common import not_found


def _summary(membership: Membership, user: User) -> MemberSummary:
    return MemberSummary(
        membership_id=membership.id,
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=membership.role,
        status=membership.status,
        joined_at=membership.created_at,
        last_login_at=user.last_login_at,
    )


def list_members(
    db: Session, tenant: TenantContext, q: str | None, role: MembershipRole | None, status: MembershipStatus | None, *, limit: int, offset: int
) -> list[MemberSummary]:
    query = select(Membership, User).join(User, User.id == Membership.user_id).where(Membership.institution_id == tenant.institution_id)
    if q and q.strip():
        # Literal substring match; % and _ typed by the admin are not wildcards.
        needle = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{needle}%"
        query = query.where(or_(func.lower(User.full_name).like(pattern, escape="\\"), User.email.like(pattern, escape="\\")))
    if role is not None:
        query = query.where(Membership.role == role)
    if status is not None:
        query = query.where(Membership.status == status)
    query = query.order_by(func.lower(User.full_name), User.id).limit(limit).offset(offset)
    return [_summary(m, u) for m, u in db.execute(query)]


def get_member(db: Session, tenant: TenantContext, membership_id: uuid.UUID) -> MemberDetail:
    row = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.institution_id == tenant.institution_id, Membership.id == membership_id)
    ).one_or_none()
    if row is None:
        raise not_found("member", "Member")
    membership, user = row
    iid = tenant.institution_id

    enrolments = [
        MemberEnrolment(id=e.id, course_code=c.code, course_name=c.name, academic_year=e.academic_year, academic_period=e.academic_period, status=e.status)
        for e, c in db.execute(
            select(Enrolment, Course)
            .join(Course, and_(Course.institution_id == Enrolment.institution_id, Course.id == Enrolment.course_id))
            .where(Enrolment.institution_id == iid, Enrolment.student_membership_id == membership.id)
            .order_by(Enrolment.enrolled_at.desc())
        )
    ]
    teaching = [
        MemberTeaching(id=a.id, subject_code=s.code, subject_name=s.name, course_code=c.code, academic_year=a.academic_year, academic_period=a.academic_period, status=a.status)
        for a, s, c in db.execute(
            select(FacultyAssignment, Subject, Course)
            .join(Subject, and_(Subject.institution_id == FacultyAssignment.institution_id, Subject.id == FacultyAssignment.subject_id))
            .join(Course, and_(Course.institution_id == FacultyAssignment.institution_id, Course.id == FacultyAssignment.course_id))
            .where(FacultyAssignment.institution_id == iid, FacultyAssignment.faculty_membership_id == membership.id)
            .order_by(FacultyAssignment.created_at.desc())
        )
    ]
    Actor = aliased(User)
    history = [
        MemberEvent(kind=ev.kind, from_role=ev.from_role, to_role=ev.to_role, via=ev.via, actor_name=name, created_at=ev.created_at)
        for ev, name in db.execute(
            select(MembershipEvent, Actor.full_name)
            .outerjoin(Actor, Actor.id == MembershipEvent.actor_user_id)
            .where(MembershipEvent.institution_id == iid, MembershipEvent.membership_id == membership.id)
            .order_by(MembershipEvent.created_at.desc(), MembershipEvent.id)
        )
    ]
    is_self = membership.user_id == tenant.user.id
    return MemberDetail(
        **_summary(membership, user).model_dump(),
        is_self=is_self,
        manageable=not is_self and membership.role != MembershipRole.college_admin,
        enrolments=enrolments,
        teaching=teaching,
        history=history,
    )


def change_member(db: Session, tenant: TenantContext, membership_id: uuid.UUID, data: MemberChange) -> MemberDetail:
    # One implementation of the rules, shared with PATCH /api/institution/members.
    institutions.update_member(db, tenant.institution_id, tenant.user.id, membership_id, MemberUpdate(role=data.role, status=data.status))
    return get_member(db, tenant, membership_id)

"""Platform-operator membership changes, including college_admin (M5.2).

Protects the last active college admin: an institution must always keep at
least one, so it can never be locked out of its own administration.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.session import set_db_context
from app.models import Membership, MembershipRole, MembershipStatus
from app.schemas.admin import PlatformMemberChange
from app.services import institutions
from app.services.academic.common import conflict
from app.services.admin import history


def change(db: Session, operator_user_id: uuid.UUID, slug: str, membership_id: uuid.UUID, data: PlatformMemberChange) -> Membership:
    institution = institutions.get_by_slug(db, slug)
    set_db_context(db, tenant_id=institution.id, user_id=operator_user_id)
    # Lock every active admin membership of the institution: two concurrent
    # demotions cannot each see "one other admin left".
    admins = db.scalars(
        select(Membership)
        .where(
            Membership.institution_id == institution.id,
            Membership.role == MembershipRole.college_admin,
            Membership.status == MembershipStatus.active,
        )
        .with_for_update(of=Membership)
    ).all()
    membership = db.scalar(
        select(Membership).where(Membership.institution_id == institution.id, Membership.id == membership_id).with_for_update(of=Membership)
    )
    if membership is None:
        raise ApiError(404, "member_not_found", "Member not found")

    new_role = data.role or membership.role
    new_status = data.status or membership.status
    was_active_admin = membership.role == MembershipRole.college_admin and membership.status == MembershipStatus.active
    stays_active_admin = new_role == MembershipRole.college_admin and new_status == MembershipStatus.active
    if was_active_admin and not stays_active_admin and len(admins) <= 1:
        raise conflict("last_admin", "This is the institution's only active college administrator; appoint another first")

    before_role, before_status = membership.role, membership.status
    membership.role, membership.status = new_role, new_status
    history.changes(db, membership, before_role=before_role, before_status=before_status, via="platform", actor_user_id=operator_user_id)
    db.commit()
    return membership

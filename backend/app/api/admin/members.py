import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, status

from app.api.deps import AppSettings, CollegeAdmin, DbSession, Pagination
from app.models import MembershipRole, MembershipStatus
from app.schemas.admin import InvitationCreate, InvitationCreated, InvitationOut, MemberChange, MemberDetail, MemberSummary
from app.services.admin import invitations, members

router = APIRouter()


@router.get("/members", response_model=list[MemberSummary])
def list_members(
    tenant: CollegeAdmin,
    db: DbSession,
    page: Pagination,
    q: str | None = None,
    role: MembershipRole | None = None,
    status: MembershipStatus | None = None,
):
    """Search by name or email; filter by role and status."""
    return members.list_members(db, tenant, q, role, status, limit=page.limit, offset=page.offset)


@router.get("/members/{membership_id}", response_model=MemberDetail)
def get_member(membership_id: uuid.UUID, tenant: CollegeAdmin, db: DbSession):
    """Member with enrolments, teaching assignments and membership history."""
    return members.get_member(db, tenant, membership_id)


@router.patch("/members/{membership_id}", response_model=MemberDetail)
def change_member(membership_id: uuid.UUID, body: MemberChange, tenant: CollegeAdmin, db: DbSession):
    return members.change_member(db, tenant, membership_id, body)


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(
    tenant: CollegeAdmin, db: DbSession, page: Pagination, status: Literal["pending", "accepted", "revoked", "expired"] | None = None
):
    return invitations.list_invitations(db, tenant, status, limit=page.limit, offset=page.offset)


@router.post("/invitations", status_code=status.HTTP_201_CREATED, response_model=InvitationCreated)
def create_invitation(body: InvitationCreate, tenant: CollegeAdmin, db: DbSession, settings: AppSettings, background: BackgroundTasks):
    """Invite an email as student or faculty. The accept link is returned once."""
    created, email = invitations.create(db, settings, tenant, body)
    background.add_task(invitations.deliver, settings, email)
    return created


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationOut)
def revoke_invitation(invitation_id: uuid.UUID, tenant: CollegeAdmin, db: DbSession):
    return invitations.revoke(db, tenant, invitation_id)

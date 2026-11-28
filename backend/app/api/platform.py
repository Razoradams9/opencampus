import uuid

from fastapi import APIRouter, status

from app.api.deps import DbSession, PlatformAdmin
from app.schemas.institution import InstitutionCreate, InstitutionOut, InstitutionUpdate, MemberOut, ProvisionAdminRequest
from app.schemas.admin import PlatformMemberChange
from app.services import institutions as service
from app.services.admin import platform_members

router = APIRouter(prefix="/platform", tags=["platform"])


@router.post("/institutions", status_code=status.HTTP_201_CREATED, response_model=InstitutionOut)
def create_institution(body: InstitutionCreate, _: PlatformAdmin, db: DbSession):
    return service.create(db, body)


@router.patch("/institutions/{slug}", response_model=InstitutionOut)
def update_institution(slug: str, body: InstitutionUpdate, _: PlatformAdmin, db: DbSession):
    return service.update(db, slug, body)


@router.post("/institutions/{slug}/admins", status_code=status.HTTP_201_CREATED, response_model=MemberOut)
def provision_admin(slug: str, body: ProvisionAdminRequest, operator: PlatformAdmin, db: DbSession):
    membership = service.provision_college_admin(db, slug, body.email, operator.user.id)
    return MemberOut(
        membership_id=membership.id,
        user_id=membership.user_id,
        full_name=membership.user.full_name,
        email=membership.user.email,
        role=membership.role,
        status=membership.status,
    )


@router.patch("/institutions/{slug}/members/{membership_id}", response_model=MemberOut)
def change_member(slug: str, membership_id: uuid.UUID, body: PlatformMemberChange, operator: PlatformAdmin, db: DbSession):
    """Change any membership, including college_admin. Refuses to remove the
    institution's last active college administrator."""
    membership = platform_members.change(db, operator.user.id, slug, membership_id, body)
    return MemberOut(
        membership_id=membership.id,
        user_id=membership.user_id,
        full_name=membership.user.full_name,
        email=membership.user.email,
        role=membership.role,
        status=membership.status,
    )

from fastapi import APIRouter

from app.api.deps import CollegeAdmin, DbSession
from app.schemas.admin import InstitutionOverview, InstitutionSettingsOut, InstitutionSettingsUpdate
from app.services.admin import institution as service

router = APIRouter()


@router.get("/overview", response_model=InstitutionOverview)
def overview(tenant: CollegeAdmin, db: DbSession):
    """Operational figures for the active institution, computed live."""
    return service.overview(db, tenant)


@router.get("/institution", response_model=InstitutionSettingsOut)
def get_settings(tenant: CollegeAdmin, db: DbSession):
    return service.get_settings(db, tenant)


@router.patch("/institution", response_model=InstitutionSettingsOut)
def update_settings(body: InstitutionSettingsUpdate, tenant: CollegeAdmin, db: DbSession):
    return service.update_settings(db, tenant, body)

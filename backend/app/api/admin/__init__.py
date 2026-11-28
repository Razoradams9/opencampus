"""/api/admin: institution administration (M5).

Every route requires the college_admin role in the session's active
institution (require_roles reads it from the membership row). Students,
faculty and platform admins without a membership get 403.
"""

from fastapi import APIRouter

from app.api.admin import institution, members

router = APIRouter(prefix="/admin", tags=["admin"])
router.include_router(institution.router)
router.include_router(members.router)

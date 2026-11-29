import uuid

from fastapi import APIRouter

from app.api.deps import CurrentTenant, DbSession, Pagination
from app.notifications import service
from app.schemas.notifications import NotificationOut, Preferences, PreferencesUpdate, UnreadCount

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(tenant: CurrentTenant, db: DbSession, page: Pagination, unread_only: bool = False):
    """The caller's notifications in the active institution, newest first (expired ones hidden)."""
    return service.list_mine(db, tenant, unread_only, limit=page.limit, offset=page.offset)


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(tenant: CurrentTenant, db: DbSession):
    return UnreadCount(unread=service.unread_count(db, tenant))


@router.post("/read-all", response_model=UnreadCount)
def read_all(tenant: CurrentTenant, db: DbSession):
    service.mark_all_read(db, tenant)
    return UnreadCount(unread=0)


@router.get("/preferences", response_model=Preferences)
def get_preferences(tenant: CurrentTenant, db: DbSession):
    return service.get_preferences(db, tenant)


@router.put("/preferences", response_model=Preferences)
def update_preferences(body: PreferencesUpdate, tenant: CurrentTenant, db: DbSession):
    return service.update_preferences(db, tenant, body)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: uuid.UUID, tenant: CurrentTenant, db: DbSession):
    return service.mark_read(db, tenant, notification_id)

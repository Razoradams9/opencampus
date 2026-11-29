"""Inbox operations for the signed-in member. Every query filters by the
session's institution and user; RLS enforces the same pair."""

import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.errors import ApiError
from app.core.security import utcnow
from app.models import Notification, NotificationPreference
from app.notifications.dispatch import CATEGORY
from app.schemas.notifications import NotificationOut, Preferences, PreferencesUpdate

FIELDS = ("announcements", "assignments", "assignment_reminders", "timetable", "community")


def _mine(tenant: TenantContext):
    now = utcnow()
    return (
        Notification.institution_id == tenant.institution_id,
        Notification.user_id == tenant.user.id,
        or_(Notification.expires_at.is_(None), Notification.expires_at > now),
    )


def _out(n: Notification) -> NotificationOut:
    return NotificationOut(id=n.id, kind=n.kind, category=CATEGORY[n.kind], title=n.title, message=n.message,
                           ref_kind=n.ref_kind, ref_id=n.ref_id, read=n.read_at is not None, created_at=n.created_at)


def list_mine(db: Session, tenant: TenantContext, unread_only: bool, *, limit: int, offset: int) -> list[NotificationOut]:
    q = select(Notification).where(*_mine(tenant))
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    return [_out(n) for n in db.scalars(q.order_by(Notification.created_at.desc(), Notification.id).limit(limit).offset(offset))]


def unread_count(db: Session, tenant: TenantContext) -> int:
    return db.scalar(select(func.count()).select_from(Notification).where(*_mine(tenant), Notification.read_at.is_(None))) or 0


def mark_read(db: Session, tenant: TenantContext, notification_id: uuid.UUID) -> NotificationOut:
    n = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.institution_id == tenant.institution_id,
                                             Notification.user_id == tenant.user.id))
    if n is None:
        raise ApiError(404, "notification_not_found", "Notification not found")
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()
    return _out(n)


def mark_all_read(db: Session, tenant: TenantContext) -> int:
    result = db.execute(update(Notification).where(Notification.institution_id == tenant.institution_id, Notification.user_id == tenant.user.id,
                                                   Notification.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return result.rowcount or 0


def get_preferences(db: Session, tenant: TenantContext) -> Preferences:
    p = db.get(NotificationPreference, (tenant.institution_id, tenant.user.id))
    return Preferences(**{f: getattr(p, f) for f in FIELDS}) if p else Preferences()


def update_preferences(db: Session, tenant: TenantContext, data: PreferencesUpdate) -> Preferences:
    changes = data.changes()
    if changes:
        stmt = insert(NotificationPreference).values(institution_id=tenant.institution_id, user_id=tenant.user.id, **changes)
        db.execute(stmt.on_conflict_do_update(index_elements=["institution_id", "user_id"], set_={**changes, "updated_at": func.now()}))
        db.commit()
    return get_preferences(db, tenant)

"""Calendar subscription tokens. Secrets are random (256 bits), prefixed
"ocf_", shown once, and stored as SHA-256 hashes. Lookup is by hash; the
feed then runs as its owner with the owner's *current* permissions, so a
withdrawn enrolment or suspended membership is reflected immediately."""

import hashlib
import secrets

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.security import utcnow
from app.db.session import set_db_context
from app.models import CalendarFeed, InstitutionStatus, Membership, MembershipStatus, User
from app.schemas.calendar import FeedCreated, FeedStatus

PREFIX = "ocf_"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _active(db: Session, tenant: TenantContext) -> CalendarFeed | None:
    return db.scalar(select(CalendarFeed).where(CalendarFeed.institution_id == tenant.institution_id, CalendarFeed.user_id == tenant.user.id,
                                                CalendarFeed.revoked_at.is_(None)))


def status(db: Session, tenant: TenantContext) -> FeedStatus:
    f = _active(db, tenant)
    return FeedStatus(active=f is not None, hint=f.token_hint if f else None, created_at=f.created_at if f else None, last_used_at=f.last_used_at if f else None)


def _revoke_all(db: Session, tenant: TenantContext) -> None:
    db.execute(update(CalendarFeed).where(CalendarFeed.institution_id == tenant.institution_id, CalendarFeed.user_id == tenant.user.id,
                                          CalendarFeed.revoked_at.is_(None)).values(revoked_at=utcnow()))


def rotate(db: Session, tenant: TenantContext) -> FeedCreated:
    """Create a feed token, revoking any previous one."""
    _revoke_all(db, tenant)
    token = PREFIX + secrets.token_urlsafe(32)
    feed = CalendarFeed(institution_id=tenant.institution_id, user_id=tenant.user.id, membership_id=tenant.membership.id,
                        token_hash=hash_token(token), token_hint=token[-4:])
    db.add(feed)
    db.flush()
    db.commit()
    return FeedCreated(active=True, hint=feed.token_hint, created_at=feed.created_at, last_used_at=None, token=token, path=f"/api/calendar/feed/{token}.ics")


def revoke(db: Session, tenant: TenantContext) -> FeedStatus:
    _revoke_all(db, tenant)
    db.commit()
    return FeedStatus(active=False, hint=None, created_at=None, last_used_at=None)


def resolve(db: Session, token: str) -> TenantContext | None:
    """The owner of an active token, with a live tenant context, or None."""
    if not token.startswith(PREFIX) or not 20 <= len(token) <= 100:
        return None
    digest = hash_token(token)
    db.execute(text("SELECT set_config('app.feed_token_hash', :h, true)"), {"h": digest})
    feed = db.scalar(select(CalendarFeed).where(CalendarFeed.token_hash == digest, CalendarFeed.revoked_at.is_(None)))
    if feed is None:
        return None
    set_db_context(db, tenant_id=feed.institution_id, user_id=feed.user_id)
    membership = db.scalar(select(Membership).where(Membership.institution_id == feed.institution_id, Membership.id == feed.membership_id))
    user = db.get(User, feed.user_id)
    if (membership is None or user is None or membership.user_id != feed.user_id or membership.status != MembershipStatus.active
            or membership.institution.status != InstitutionStatus.active or not user.is_active):
        return None
    feed.last_used_at = utcnow()
    return TenantContext(user, None, membership.institution, membership)  # type: ignore[arg-type]

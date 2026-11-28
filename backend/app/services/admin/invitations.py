"""Invitations (M5.2).

Lifecycle: an admin creates an invitation for an email and a student or
faculty role -> a 256-bit opaque token is generated; only its SHA-256 hash is
stored -> the accept link (token in the URL *fragment*, so it never reaches
server logs) is emailed and shown once to the admin -> the invitee accepts
while signed in with that email, or creates their account from the link ->
the invitation is consumed atomically (single use). Pending invitations
expire after INVITATION_TTL and can be revoked.

Tokens are read without a tenant only through the invitations_select_by_token
RLS policy: the service sets app.invitation_token for the current
transaction, so the lookup sees at most that one row.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import Settings
from app.core.errors import ApiError, forbidden
from app.core.security import hash_password, hash_refresh_token, new_opaque_token, utcnow
from app.db.session import set_db_context
from app.models import (
    Institution,
    InstitutionStatus,
    Invitation,
    Membership,
    MembershipEventKind,
    MembershipRole,
    MembershipStatus,
    User,
)
from app.schemas.admin import InvitationCreate, InvitationCreated, InvitationLookup, InvitationOut
from app.services.academic.common import conflict, constraint_name, not_found
from app.services.admin import history
from app.services.auth import normalise_email
from app.services.email import get_email_sender

INVITATION_TTL = timedelta(days=7)


def hash_token(token: str) -> str:
    return hash_refresh_token(token)  # SHA-256 of a 256-bit random value


def status_of(inv: Invitation, now) -> str:
    if inv.accepted_at:
        return "accepted"
    if inv.revoked_at:
        return "revoked"
    if inv.expires_at <= now:
        return "expired"
    return "pending"


def _out(inv: Invitation, creator_name: str, now) -> InvitationOut:
    return InvitationOut(
        id=inv.id, email=inv.email, role=inv.role, status=status_of(inv, now), created_by=creator_name,
        created_at=inv.created_at, expires_at=inv.expires_at, accepted_at=inv.accepted_at, revoked_at=inv.revoked_at,
    )


def _creator_names(db: Session, institution_id: uuid.UUID, membership_ids) -> dict:
    if not membership_ids:
        return {}
    return dict(
        db.execute(
            select(Membership.id, User.full_name)
            .join(User, User.id == Membership.user_id)
            .where(Membership.institution_id == institution_id, Membership.id.in_(membership_ids))
        ).all()
    )


# ---- Admin side ------------------------------------------------------------------


@dataclass
class PendingInvitationEmail:
    to: str
    institution_name: str
    role: str
    link: str


def create(db: Session, settings: Settings, tenant: TenantContext, data: InvitationCreate) -> tuple[InvitationCreated, PendingInvitationEmail]:
    email = normalise_email(data.email)
    iid = tenant.institution_id
    existing = db.scalar(
        select(Membership).join(User, User.id == Membership.user_id).where(Membership.institution_id == iid, User.email == email)
    )
    if existing is not None:
        raise conflict("already_member", "This person is already a member of your institution")

    now = utcnow()
    # A stale (expired) pending invitation would block the unique index: retire it.
    for stale in db.scalars(
        select(Invitation).where(
            Invitation.institution_id == iid, Invitation.email == email,
            Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None), Invitation.expires_at <= now,
        )
    ):
        stale.revoked_at = now

    raw = new_opaque_token()
    invitation = Invitation(
        institution_id=iid, email=email, role=MembershipRole(data.role), token_hash=hash_token(raw),
        created_by_membership_id=tenant.membership.id, created_at=now, expires_at=now + INVITATION_TTL,
    )
    db.add(invitation)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if constraint_name(exc) == "uq_invitations_pending":
            raise conflict("invitation_pending", "A pending invitation already exists for this email; revoke it to send a new one") from None
        raise
    db.commit()

    link = f"{settings.frontend_url}/invite#token={raw}"
    out = InvitationCreated(
        **_out(invitation, tenant.user.full_name, now).model_dump(),
        accept_url=link,
        delivery=settings.email_mode,
    )
    return out, PendingInvitationEmail(to=email, institution_name=tenant.institution.name, role=invitation.role.value, link=link)


def deliver(settings: Settings, pending: PendingInvitationEmail) -> None:
    body = (
        f"You have been invited to join {pending.institution_name} on OpenCampus as {pending.role}.\n\n"
        f"Accept the invitation (valid for {INVITATION_TTL.days} days, single use):\n{pending.link}\n\n"
        "If you were not expecting this, ignore this email."
    )
    try:
        get_email_sender(settings).send(pending.to, f"Invitation to {pending.institution_name}", body)
    except Exception:  # delivery is best-effort; the admin also has the link
        import logging

        logging.getLogger("opencampus.invitations").exception("invitation email failed")


def list_invitations(db: Session, tenant: TenantContext, status: str | None, *, limit: int, offset: int) -> list[InvitationOut]:
    now = utcnow()
    query = select(Invitation).where(Invitation.institution_id == tenant.institution_id)
    if status == "pending":
        query = query.where(Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None), Invitation.expires_at > now)
    elif status == "accepted":
        query = query.where(Invitation.accepted_at.is_not(None))
    elif status == "revoked":
        query = query.where(Invitation.revoked_at.is_not(None))
    elif status == "expired":
        query = query.where(Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None), Invitation.expires_at <= now)
    rows = list(db.scalars(query.order_by(Invitation.created_at.desc(), Invitation.id).limit(limit).offset(offset)))
    names = _creator_names(db, tenant.institution_id, {r.created_by_membership_id for r in rows})
    return [_out(r, names.get(r.created_by_membership_id, ""), now) for r in rows]


def revoke(db: Session, tenant: TenantContext, invitation_id: uuid.UUID) -> InvitationOut:
    inv = db.scalar(
        select(Invitation).where(Invitation.institution_id == tenant.institution_id, Invitation.id == invitation_id).with_for_update()
    )
    if inv is None:
        raise not_found("invitation", "Invitation")
    now = utcnow()
    if status_of(inv, now) == "accepted":
        raise conflict("invitation_accepted", "An accepted invitation cannot be revoked; suspend the membership instead")
    if inv.revoked_at is None:
        inv.revoked_at = now
        db.flush()
        db.commit()
    names = _creator_names(db, tenant.institution_id, {inv.created_by_membership_id})
    return _out(inv, names.get(inv.created_by_membership_id, ""), now)


# ---- Invitee side ------------------------------------------------------------------


def _find(db: Session, token: str, *, lock: bool = False, user_id: uuid.UUID | None = None) -> Invitation:
    """Exactly the invitation with this token, via the token RLS policy.

    With lock=True the row is then re-read FOR UPDATE inside the invitation's
    own tenant context (row locks need the tenant UPDATE policy), which also
    scopes everything that follows to that one institution.
    """
    digest = hash_token(token)
    db.execute(text("SELECT set_config('app.invitation_token', :h, true)"), {"h": digest})
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == digest))
    if inv is None:
        raise ApiError(404, "invitation_not_found", "This invitation link is not valid")
    if lock:
        set_db_context(db, tenant_id=inv.institution_id, user_id=user_id)
        inv = db.scalar(
            select(Invitation).where(Invitation.institution_id == inv.institution_id, Invitation.id == inv.id).with_for_update().execution_options(populate_existing=True)
        )
    return inv


def lookup(db: Session, token: str) -> InvitationLookup:
    inv = _find(db, token)
    institution = db.get(Institution, inv.institution_id)
    return InvitationLookup(
        institution_name=institution.name, institution_slug=institution.slug, email=inv.email, role=inv.role,
        status=status_of(inv, utcnow()), expires_at=inv.expires_at,
        account_exists=db.scalar(select(User.id).where(User.email == inv.email)) is not None,
    )


def _consume(db: Session, inv: Invitation, user: User) -> Membership:
    """Create the membership and mark the invitation accepted (same transaction)."""
    now = utcnow()
    state = status_of(inv, now)
    if state != "pending":
        raise ApiError(410, f"invitation_{state}", f"This invitation is {state}")
    institution = db.get(Institution, inv.institution_id)
    if institution is None or institution.status != InstitutionStatus.active:
        raise forbidden("institution_inactive", "This institution is not active")
    if normalise_email(user.email) != inv.email:
        raise forbidden("invitation_email_mismatch", "This invitation was sent to a different email address")

    # Everything below runs in the invitation's own institution, never another.
    set_db_context(db, tenant_id=inv.institution_id, user_id=user.id)
    existing = db.scalar(select(Membership).where(Membership.institution_id == inv.institution_id, Membership.user_id == user.id))
    if existing is not None:
        if existing.status == MembershipStatus.suspended:
            raise conflict("membership_suspended", "Your membership here is suspended; contact the institution")
        raise conflict("already_member", "You are already a member of this institution")
    membership = Membership(institution_id=inv.institution_id, user_id=user.id, role=inv.role)
    db.add(membership)
    db.flush()
    inv.accepted_at = now
    inv.accepted_membership_id = membership.id
    history.record(db, institution_id=inv.institution_id, membership_id=membership.id, kind=MembershipEventKind.joined,
                   via="invitation", actor_user_id=user.id, to_role=inv.role)
    db.flush()
    return membership


def accept(db: Session, user: User, session, token: str) -> None:
    inv = _find(db, token, lock=True, user_id=user.id)
    _consume(db, inv, user)
    session.active_institution_id = inv.institution_id  # land in the new institution
    db.commit()


def register(db: Session, settings: Settings, token: str, full_name: str, password: str, user_agent: str | None):
    """Create an account for the invited email and accept in one step."""
    from app.services.auth import _start_session

    inv = _find(db, token, lock=True)
    if status_of(inv, utcnow()) != "pending":
        raise ApiError(410, f"invitation_{status_of(inv, utcnow())}", f"This invitation is {status_of(inv, utcnow())}")
    if db.scalar(select(User.id).where(User.email == inv.email)) is not None:
        raise conflict("account_exists", "An account with this email exists; sign in to accept the invitation")
    user = User(email=inv.email, full_name=full_name, password_hash=hash_password(password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("account_exists", "An account with this email exists; sign in to accept the invitation") from None
    _consume(db, inv, user)
    tokens = _start_session(db, settings, user, inv.institution_id, user_agent)
    db.commit()
    return tokens

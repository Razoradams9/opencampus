import uuid

from sqlalchemy.orm import Session

from app.models import MembershipEvent, MembershipEventKind, MembershipRole


def record(
    db: Session,
    *,
    institution_id: uuid.UUID,
    membership_id: uuid.UUID,
    kind: MembershipEventKind,
    via: str,
    actor_user_id: uuid.UUID | None,
    from_role: MembershipRole | None = None,
    to_role: MembershipRole | None = None,
) -> None:
    """Append a membership event (the table is insert-only for the app role).
    Runs in the caller's transaction and tenant context."""
    db.add(
        MembershipEvent(
            institution_id=institution_id,
            membership_id=membership_id,
            kind=kind,
            via=via,
            actor_user_id=actor_user_id,
            from_role=from_role,
            to_role=to_role,
        )
    )


def changes(db: Session, membership, *, before_role, before_status, via: str, actor_user_id) -> None:
    """Record the events implied by a role and/or status change."""
    from app.models import MembershipStatus

    if membership.role != before_role:
        record(db, institution_id=membership.institution_id, membership_id=membership.id, kind=MembershipEventKind.role_changed,
               via=via, actor_user_id=actor_user_id, from_role=before_role, to_role=membership.role)
    payload = {}
    if membership.role != before_role:
        payload["role"] = membership.role.value
    if membership.status != before_status:
        payload["status"] = membership.status.value
    if payload:
        from app.models import NotificationKind
        from app.notifications.events import emit

        emit(db, membership.institution_id, NotificationKind.membership_changed, membership.id, actor_user_id=actor_user_id, payload=payload)
    if membership.status != before_status:
        kind = MembershipEventKind.suspended if membership.status == MembershipStatus.suspended else MembershipEventKind.reactivated
        record(db, institution_id=membership.institution_id, membership_id=membership.id, kind=kind, via=via, actor_user_id=actor_user_id)

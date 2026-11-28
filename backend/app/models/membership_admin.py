"""Membership history and invitations (M5.2)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, ForeignKeyConstraint, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import MembershipEventKind, MembershipRole

membership_role = Enum(MembershipRole, name="membership_role", create_type=False)


class MembershipEvent(Base):
    """Append-only history of a membership (the runtime role may only INSERT
    and SELECT). actor_user_id is NULL for system actions (e.g. the CLI)."""

    __tablename__ = "membership_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "membership_id"],
            ["memberships.institution_id", "memberships.id"],
            name="fk_membership_events_membership_same_institution",
            ondelete="RESTRICT",
        ),
        Index("ix_membership_events_membership", "institution_id", "membership_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    kind: Mapped[MembershipEventKind] = mapped_column(Enum(MembershipEventKind, name="membership_event_kind"), nullable=False)
    from_role: Mapped[MembershipRole | None] = mapped_column(membership_role)
    to_role: Mapped[MembershipRole | None] = mapped_column(membership_role)
    via: Mapped[str] = mapped_column(String(20), nullable=False)  # registration | invitation | admin | platform | cli
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Invitation(Base):
    """An invitation to join one institution with a student or faculty role.

    Only the SHA-256 hash of the opaque token is stored. Reading by token from
    outside a tenant context is possible only through the RLS policy that
    matches token_hash against the transaction-local app.invitation_token
    setting, so a lookup can never list or reach other invitations.
    """

    __tablename__ = "invitations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "created_by_membership_id"],
            ["memberships.institution_id", "memberships.id"],
            name="fk_invitations_creator_same_institution",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["institution_id", "accepted_membership_id"],
            ["memberships.institution_id", "memberships.id"],
            name="fk_invitations_accepted_membership_same_institution",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_invitations_institution", ondelete="RESTRICT"),
        # Invitations can never grant college_admin (or platform rights, which are not a role at all).
        CheckConstraint("role IN ('student', 'faculty')", name="role_invitable"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint("accepted_at IS NULL OR revoked_at IS NULL", name="accepted_or_revoked"),
        CheckConstraint("(accepted_at IS NULL) = (accepted_membership_id IS NULL)", name="acceptance_complete"),
        Index(
            "uq_invitations_pending",
            "institution_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
        Index("ix_invitations_institution", "institution_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[MembershipRole] = mapped_column(membership_role, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

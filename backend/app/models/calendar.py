"""Calendar subscription feeds (M7.3).

A feed token is a random opaque secret shown to its owner once. Only its
SHA-256 hash is stored, so a database leak does not expose working feed
URLs. A token belongs to one member of one institution, is never derived
from a user id, and can be revoked or rotated (rotation revokes the old one).
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CalendarFeed(Base):
    __tablename__ = "calendar_feeds"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_calendar_feeds_institution", ondelete="RESTRICT"),
        ForeignKeyConstraint(["institution_id", "membership_id"], ["memberships.institution_id", "memberships.id"],
                             name="fk_calendar_feeds_membership", ondelete="RESTRICT"),
        ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_calendar_feeds_user", ondelete="CASCADE"),
        Index("uq_calendar_feeds_token_hash", "token_hash", unique=True),
        Index("uq_calendar_feeds_active", "institution_id", "user_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 hex of the secret
    token_hint: Mapped[str] = mapped_column(String(8), nullable=False)  # last 4 chars, to recognise it in the UI
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

"""In-app notifications (M7.2).

notification_events is a transactional outbox: services insert one row in
the SAME transaction as the academic change, so an event exists if and only
if the change committed. A dispatcher turns events into notifications after
the response; a sweeper retries anything left over.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import NotificationKind

notification_kind = Enum(NotificationKind, name="notification_kind")


class NotificationEvent(Base):
    __tablename__ = "notification_events"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_notification_events_institution", ondelete="RESTRICT"),
        Index("ix_notification_events_pending", "institution_id", "created_at", postgresql_where=text("processed_at IS NULL")),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[NotificationKind] = mapped_column(notification_kind, nullable=False)
    ref_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)  # the academic record it is about
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # not notified about their own action
    payload: Mapped[dict | None] = mapped_column(JSONB)  # small, non-sensitive facts (e.g. new status)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(String(120))  # exception class only, never content


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_notifications_institution", ondelete="RESTRICT"),
        # One notification per recipient per logical event: re-processing is harmless.
        UniqueConstraint("institution_id", "user_id", "dedupe_key", name="uq_notifications_dedupe"),
        Index("ix_notifications_inbox", "institution_id", "user_id", "created_at"),
        Index("ix_notifications_unread", "institution_id", "user_id", postgresql_where=text("read_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[NotificationKind] = mapped_column(notification_kind, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    ref_kind: Mapped[str | None] = mapped_column(String(20))
    ref_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationPreference(Base):
    """Optional categories a member may switch off. Account notifications are
    essential and have no switch."""

    __tablename__ = "notification_preferences"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_notification_preferences_institution", ondelete="RESTRICT"),
    )

    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    announcements: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    assignments: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    assignment_reminders: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    timetable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    community: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

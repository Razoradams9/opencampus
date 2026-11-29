"""AI assistant persistence (M6.1).

Conversations belong to one user in one institution. RLS requires BOTH the
session's tenant and app_current_user() to match, so even a query that
forgets its filters cannot read another person's conversations. Messages are
immutable (no UPDATE grant); a user may delete their own conversation, which
removes its messages (ON DELETE CASCADE).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import AIMessageRole


class AIConversation(TimestampMixin, Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_ai_conversations_institution", ondelete="RESTRICT"),
        UniqueConstraint("institution_id", "id", "user_id", name="uq_ai_conversations_owner"),
        Index("ix_ai_conversations_owner", "institution_id", "user_id", "updated_at"),
        CheckConstraint("length(btrim(title)) > 0", name="title_present"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)


class AIMessage(Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        # Pins the message to its conversation's institution AND owner.
        ForeignKeyConstraint(
            ["institution_id", "conversation_id", "user_id"],
            ["ai_conversations.institution_id", "ai_conversations.id", "ai_conversations.user_id"],
            name="fk_ai_messages_conversation_owner",
            ondelete="CASCADE",
        ),
        # Deterministic order: a per-conversation position, never just timestamps.
        UniqueConstraint("conversation_id", "position", name="uq_ai_messages_position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("length(content) > 0", name="content_present"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[AIMessageRole] = mapped_column(Enum(AIMessageRole, name="ai_message_role"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Usage tracking (assistant messages): which model answered and its token cost.
    model: Mapped[str | None] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Records supplied with this answer (M6.2): [{tag, kind, id, title, subject, cited}, ...].
    # References only; the content itself stays in its source table.
    sources: Mapped[list | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

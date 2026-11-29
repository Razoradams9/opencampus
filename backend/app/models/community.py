"""Communities and discussions (M7.1). Tenant-owned: RLS.

History is preserved: threads and replies are never deleted (no DELETE
grant). Removal sets removed_at/removed_by and the API hides the body.
Authors are memberships of the same institution (composite FKs); the API
always takes the author from the session.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.models.enums import CommunityKind, CommunityStatus


def _author_fk(table: str, column: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["institution_id", column], ["memberships.institution_id", "memberships.id"],
        name=f"fk_{table}_{column.replace('_membership_id', '')}_same_institution", ondelete="RESTRICT",
    )


class Community(TimestampMixin, Base):
    __tablename__ = "communities"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_communities_institution", ondelete="RESTRICT"),
        ForeignKeyConstraint(["institution_id", "course_id"], ["courses.institution_id", "courses.id"],
                             name="fk_communities_course_same_institution", ondelete="RESTRICT"),
        ForeignKeyConstraint(["institution_id", "course_id", "subject_id"], ["subjects.institution_id", "subjects.course_id", "subjects.id"],
                             name="fk_communities_subject_in_course", ondelete="RESTRICT"),
        _author_fk("communities", "created_by_membership_id"),
        UniqueConstraint("institution_id", "id", name="uq_communities_institution_id"),
        CheckConstraint(
            "(kind = 'institution' AND course_id IS NULL AND subject_id IS NULL)"
            " OR (kind = 'course' AND course_id IS NOT NULL AND subject_id IS NULL)"
            " OR (kind = 'subject' AND course_id IS NOT NULL AND subject_id IS NOT NULL)",
            name="kind_target",
        ),
        CheckConstraint("length(btrim(name)) > 0", name="name_present"),
        Index("ix_communities_target", "institution_id", "kind", "course_id", "subject_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[CommunityKind] = mapped_column(Enum(CommunityKind, name="community_kind"), nullable=False)
    course_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[CommunityStatus] = mapped_column(
        Enum(CommunityStatus, name="community_status"), nullable=False, server_default=CommunityStatus.active.value
    )


class DiscussionThread(TimestampMixin, Base):
    __tablename__ = "discussion_threads"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id", "community_id"], ["communities.institution_id", "communities.id"],
                             name="fk_discussion_threads_community_same_institution", ondelete="RESTRICT"),
        _author_fk("discussion_threads", "author_membership_id"),
        _author_fk("discussion_threads", "removed_by_membership_id"),
        UniqueConstraint("institution_id", "id", name="uq_discussion_threads_institution_id"),
        CheckConstraint("length(btrim(title)) > 0 AND length(btrim(body)) > 0", name="content_present"),
        CheckConstraint("(removed_at IS NULL) = (removed_by_membership_id IS NULL)", name="removal_complete"),
        Index("ix_discussion_threads_feed", "institution_id", "community_id", "pinned", "last_activity_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    community_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class DiscussionReply(TimestampMixin, Base):
    __tablename__ = "discussion_replies"
    __table_args__ = (
        ForeignKeyConstraint(["institution_id", "thread_id"], ["discussion_threads.institution_id", "discussion_threads.id"],
                             name="fk_discussion_replies_thread_same_institution", ondelete="RESTRICT"),
        _author_fk("discussion_replies", "author_membership_id"),
        _author_fk("discussion_replies", "removed_by_membership_id"),
        CheckConstraint("length(btrim(body)) > 0", name="body_present"),
        CheckConstraint("(removed_at IS NULL) = (removed_by_membership_id IS NULL)", name="removal_complete"),
        Index("ix_discussion_replies_thread", "institution_id", "thread_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    institution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    thread_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

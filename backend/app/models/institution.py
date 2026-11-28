import uuid

from sqlalchemy import Boolean, CheckConstraint, Enum, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import InstitutionStatus


class Institution(TimestampMixin, Base):
    """A college/tenant. Global registry: not itself tenant-owned."""

    __tablename__ = "institutions"
    __table_args__ = (
        CheckConstraint(r"slug ~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$'", name="slug_format"),
        CheckConstraint("website_url IS NULL OR website_url ~ '^https?://'", name="website_scheme"),
        CheckConstraint("current_academic_year IS NULL OR current_academic_year ~ '^[0-9]{4}-[0-9]{2}$'", name="academic_year_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[InstitutionStatus] = mapped_column(
        Enum(InstitutionStatus, name="institution_status"), nullable=False, server_default=InstitutionStatus.active.value
    )
    # Off by default: an institution must opt in to public student sign-up.
    allow_self_registration: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # IANA zone (e.g. "Asia/Kolkata") used to interpret timetable weeks.
    # Timestamps are always stored in UTC; this only affects day/week boundaries.
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="UTC")

    # Profile and academic defaults, editable by the institution's college
    # admins (M5.1). Slug, status, registration and timezone stay platform-managed.
    description: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(String(320))
    contact_phone: Mapped[str | None] = mapped_column(String(40))
    website_url: Mapped[str | None] = mapped_column(String(2048))
    address: Mapped[str | None] = mapped_column(Text)
    current_academic_year: Mapped[str | None] = mapped_column(String(7))
    current_academic_period: Mapped[str | None] = mapped_column(String(40))

    memberships: Mapped[list["Membership"]] = relationship(back_populates="institution")  # noqa: F821

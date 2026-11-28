"""Schemas for /api/admin (M5). institution_id never appears in a request."""

import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.models.enums import (
    AnnouncementAudience,
    AnnouncementPriority,
    InstitutionStatus,
)
from app.schemas.academic import AcademicPeriod, AcademicYear, HttpUrlText, Name, PatchModel, UtcOut


def _phone(value: str) -> str:
    value = " ".join(value.split())
    if not re.fullmatch(r"\+?[0-9 ()./-]{5,40}", value):
        raise ValueError("use digits, spaces and + ( ) - . / only")
    return value


Phone = Annotated[str, Field(min_length=5, max_length=40), AfterValidator(_phone)]


class InstitutionSettingsOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    status: InstitutionStatus
    timezone: str
    allow_self_registration: bool
    description: str | None
    contact_email: str | None
    contact_phone: str | None
    website_url: str | None
    address: str | None
    current_academic_year: str | None
    current_academic_period: str | None
    created_at: datetime
    updated_at: datetime


class InstitutionSettingsUpdate(PatchModel):
    """Fields a college admin may change. Slug, status, self-registration and
    timezone are platform-managed and rejected here (unknown field -> 422)."""

    NULLABLE = frozenset(
        {"description", "contact_email", "contact_phone", "website_url", "address", "current_academic_year", "current_academic_period"}
    )

    name: Name | None = None
    description: Annotated[str | None, Field(default=None, max_length=4000)] = None
    contact_email: EmailStr | None = None
    contact_phone: Phone | None = None
    website_url: HttpUrlText | None = None
    address: Annotated[str | None, Field(default=None, max_length=1000)] = None
    current_academic_year: AcademicYear | None = None
    current_academic_period: AcademicPeriod | None = None


class PeopleStats(BaseModel):
    students: int  # active student memberships
    faculty: int
    admins: int
    suspended: int  # suspended memberships, any role


class AcademicStats(BaseModel):
    active_courses: int
    active_subjects: int
    active_enrolments: int
    active_faculty_assignments: int
    sessions_this_week: int  # scheduled, in the institution's timezone week


class CourseworkStats(BaseModel):
    upcoming_assignments: int  # published, due within the next 14 days
    pending_submissions: int  # latest attempts not yet graded
    submissions_last_7_days: int


class DeadlineItem(BaseModel):
    id: uuid.UUID
    title: str
    subject_code: str
    course_code: str
    due_at: UtcOut
    submitted_students: int
    enrolled_students: int  # active enrolments in the course


class AnnouncementItem(BaseModel):
    id: uuid.UUID
    title: str
    priority: AnnouncementPriority
    audience: AnnouncementAudience
    target_code: str | None
    published_at: UtcOut


class InstitutionOverview(BaseModel):
    institution: InstitutionSettingsOut
    people: PeopleStats
    academics: AcademicStats
    coursework: CourseworkStats
    upcoming_deadlines: list[DeadlineItem]
    recent_announcements: list[AnnouncementItem]
    generated_at: UtcOut

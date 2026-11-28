"""Schemas for /api/admin (M5). institution_id never appears in a request."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.models.enums import (
    AnnouncementAudience,
    AnnouncementPriority,
    AssignmentStatus,
    EnrolmentStatus,
    InstitutionStatus,
    MembershipEventKind,
    MembershipRole,
    MembershipStatus,
)
from app.schemas.auth import PASSWORD_MAX, PASSWORD_MIN, StrictModel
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


# ---- Members and invitations (M5.2) ----------------------------------------


class MemberSummary(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    role: MembershipRole
    status: MembershipStatus
    joined_at: UtcOut
    last_login_at: UtcOut | None


class MemberEvent(BaseModel):
    kind: MembershipEventKind
    from_role: MembershipRole | None
    to_role: MembershipRole | None
    via: str
    actor_name: str | None  # None for system actions
    created_at: UtcOut


class MemberEnrolment(BaseModel):
    id: uuid.UUID
    course_code: str
    course_name: str
    academic_year: str
    academic_period: str
    status: EnrolmentStatus


class MemberTeaching(BaseModel):
    id: uuid.UUID
    subject_code: str
    subject_name: str
    course_code: str
    academic_year: str
    academic_period: str
    status: AssignmentStatus


class MemberDetail(MemberSummary):
    is_self: bool
    manageable: bool  # false for yourself and for other college admins
    enrolments: list[MemberEnrolment]
    teaching: list[MemberTeaching]
    history: list[MemberEvent]


class MemberChange(StrictModel):
    # Granting college_admin is platform-only (existing rule); never here.
    role: Literal["student", "faculty"] | None = None
    status: MembershipStatus | None = None


InvitableRole = Literal["student", "faculty"]


class InvitationCreate(StrictModel):
    email: EmailStr
    role: InvitableRole


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: MembershipRole
    status: str  # pending | accepted | revoked | expired
    created_by: str
    created_at: UtcOut
    expires_at: UtcOut
    accepted_at: UtcOut | None
    revoked_at: UtcOut | None


class InvitationCreated(InvitationOut):
    # Shown once, to the admin who created it, so the link can be shared
    # when email is not delivered. The token itself is never stored.
    accept_url: str
    delivery: str  # "smtp": handed to the mail server; "dev_file": saved locally, NOT delivered


class InvitationToken(StrictModel):
    token: Annotated[str, Field(min_length=20, max_length=200)]


class InvitationLookup(BaseModel):
    institution_name: str
    institution_slug: str
    email: str
    role: MembershipRole
    status: str
    expires_at: UtcOut
    account_exists: bool


class InvitationRegister(InvitationToken):
    full_name: Name
    password: Annotated[str, Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)]


class PlatformMemberChange(StrictModel):
    """Platform operators may also grant or remove college_admin."""

    role: MembershipRole | None = None
    status: MembershipStatus | None = None

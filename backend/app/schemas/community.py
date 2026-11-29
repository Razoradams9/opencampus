import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.models.enums import CommunityKind, CommunityStatus, MembershipRole
from app.schemas.academic import CourseRef, PatchModel, UtcOut
from app.schemas.auth import StrictModel


def _clean_line(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("must not be blank")
    return v


def _clean_text(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("must not be blank")
    return v


Name = Annotated[str, Field(min_length=1, max_length=120), AfterValidator(_clean_line)]
Title = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_clean_line)]
Body = Annotated[str, Field(min_length=1, max_length=20_000), AfterValidator(_clean_text)]
ReplyBody = Annotated[str, Field(min_length=1, max_length=10_000), AfterValidator(_clean_text)]
Description = Annotated[str | None, Field(default=None, max_length=2000)]


class CommunityCreate(StrictModel):
    name: Name
    description: Description = None
    kind: CommunityKind
    course_id: uuid.UUID | None = None  # for kind=course
    subject_id: uuid.UUID | None = None  # for kind=subject (course derived)

    @model_validator(mode="after")
    def _target(self):
        if self.kind == CommunityKind.institution and (self.course_id or self.subject_id):
            raise ValueError("an institution community has no course or subject")
        if self.kind == CommunityKind.course and (not self.course_id or self.subject_id):
            raise ValueError("a course community needs course_id only")
        if self.kind == CommunityKind.subject and (not self.subject_id or self.course_id):
            raise ValueError("a subject community needs subject_id only")
        return self


class CommunityUpdate(PatchModel):
    NULLABLE = frozenset({"description"})
    name: Name | None = None
    description: Description = None


class SubjectBrief(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class CommunityOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    kind: CommunityKind
    course: CourseRef | None
    subject: SubjectBrief | None
    status: CommunityStatus
    thread_count: int
    last_activity_at: UtcOut | None
    can_moderate: bool
    can_post: bool
    created_at: datetime
    updated_at: datetime


class AuthorRef(BaseModel):
    membership_id: uuid.UUID
    full_name: str
    role: MembershipRole  # shown as context ("Faculty"), never taken from input


class ThreadCreate(StrictModel):
    title: Title
    body: Body


class ThreadUpdate(PatchModel):
    title: Title | None = None
    body: Body | None = None


class ThreadModeration(StrictModel):
    action: Literal["pin", "unpin", "lock", "unlock", "archive", "unarchive"]


class ThreadOut(BaseModel):
    id: uuid.UUID
    community_id: uuid.UUID
    title: str | None  # None when removed
    body: str | None
    author: AuthorRef
    pinned: bool
    locked: bool
    archived: bool
    removed: bool
    edited_at: UtcOut | None
    reply_count: int
    last_activity_at: UtcOut
    created_at: UtcOut
    is_author: bool


class ReplyCreate(StrictModel):
    body: ReplyBody


class ReplyUpdate(StrictModel):
    body: ReplyBody


class ReplyOut(BaseModel):
    id: uuid.UUID
    thread_id: uuid.UUID
    body: str | None  # None when removed
    author: AuthorRef
    removed: bool
    removed_by_moderator: bool
    edited_at: UtcOut | None
    created_at: UtcOut
    is_author: bool


class ThreadDetail(ThreadOut):
    community: CommunityOut
    replies: list[ReplyOut]
    can_reply: bool
    can_moderate: bool

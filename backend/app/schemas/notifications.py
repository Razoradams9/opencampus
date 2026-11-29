import uuid

from pydantic import BaseModel

from app.models.enums import NotificationKind
from app.schemas.academic import PatchModel, UtcOut


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: NotificationKind
    category: str | None  # None = essential
    title: str
    message: str
    ref_kind: str | None  # announcement | assignment | session | thread
    ref_id: uuid.UUID | None
    read: bool
    created_at: UtcOut


class UnreadCount(BaseModel):
    unread: int


class Preferences(BaseModel):
    announcements: bool = True
    assignments: bool = True
    assignment_reminders: bool = True
    timetable: bool = True
    community: bool = True
    essential: list[str] = ["account"]  # informational: always delivered


class PreferencesUpdate(PatchModel):
    announcements: bool | None = None
    assignments: bool | None = None
    assignment_reminders: bool | None = None
    timetable: bool | None = None
    community: bool | None = None

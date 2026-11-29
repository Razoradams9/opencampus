import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.academic import UtcOut

EventKind = Literal["class", "deadline", "announcement"]


class EventRef(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class CalendarEvent(BaseModel):
    uid: str  # stable across exports: "{kind}-{source id}@opencampus"
    kind: EventKind
    source_id: uuid.UUID
    title: str
    starts_at: UtcOut
    ends_at: UtcOut  # == starts_at for deadlines (a moment, not a span)
    all_day: bool  # announcements: shown on their local publication date
    local_date: date  # start date in the institution's timezone
    status: Literal["scheduled", "cancelled"]
    subject: EventRef | None
    course: EventRef | None
    location: str | None
    detail: str | None
    link: str | None  # in-app path
    updated_at: UtcOut


class CalendarOut(BaseModel):
    timezone: str
    scope: Literal["personal", "institution"]
    range_start: date
    range_end: date  # exclusive
    events: list[CalendarEvent]


class FeedStatus(BaseModel):
    active: bool
    hint: str | None  # last characters of the active token
    created_at: UtcOut | None
    last_used_at: UtcOut | None


class FeedCreated(FeedStatus):
    token: str  # shown once; only its hash is stored
    path: str  # append to the API origin

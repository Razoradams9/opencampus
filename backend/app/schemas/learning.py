import uuid
from typing import Literal

from pydantic import BaseModel

from app.schemas.academic import UtcOut


class RecordRef(BaseModel):
    kind: Literal["resource", "assignment", "session", "subject"]
    id: uuid.UUID
    title: str
    subject_id: uuid.UUID | None = None


class TaskItem(BaseModel):
    id: uuid.UUID
    title: str
    subject_code: str
    subject_id: uuid.UUID
    due_at: UtcOut
    state: Literal["upcoming", "overdue_open", "overdue_closed", "submitted", "graded"]
    is_late: bool
    marks: float | None
    max_marks: float


class SessionItem(BaseModel):
    id: uuid.UUID
    subject_code: str
    subject_name: str
    start_at: UtcOut
    end_at: UtcOut
    room: str | None


class SubjectProgress(BaseModel):
    subject_id: uuid.UUID
    code: str
    name: str
    course_code: str
    resources: int
    new_resources: int  # published in the last 7 days
    assignments: int  # published and already available
    submitted: int  # of those, submitted at least once
    graded: int
    next_session_at: UtcOut | None


class Recommendation(BaseModel):
    id: str  # stable for the same rule and records
    rule: str  # which transparent rule produced it
    title: str
    explanation: str  # the basis, in plain words
    subject_code: str | None
    subject_id: uuid.UUID | None
    priority: Literal["high", "medium", "low"]
    references: list[RecordRef]
    created_at: UtcOut
    relevant_until: UtcOut | None


class StudyOverview(BaseModel):
    generated_at: UtcOut
    counts: dict[str, int]  # upcoming, overdue, submitted, graded, resources, sessions_next_7_days
    tasks: list[TaskItem]
    sessions: list[SessionItem]
    subjects: list[SubjectProgress]
    recommendations: list[Recommendation]


class PlanExplanation(BaseModel):
    text: str
    based_on: list[str]  # recommendation ids the explanation was given



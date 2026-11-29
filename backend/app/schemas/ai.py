import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from app.models.enums import AIMessageRole
from app.schemas.academic import UtcOut
from app.schemas.auth import StrictModel


def _not_blank(v: str) -> str:
    if not v.strip():
        raise ValueError("must not be blank")
    return v.strip()


class AIStatus(BaseModel):
    available: bool  # false when no provider is configured; no internals exposed


class ConversationCreate(StrictModel):
    title: Annotated[str, Field(min_length=1, max_length=120), AfterValidator(_not_blank)] | None = None


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    message_count: int
    created_at: UtcOut
    updated_at: UtcOut


class MessageCreate(StrictModel):
    # Bounded so one request cannot carry an essay-sized prompt.
    content: Annotated[str, Field(min_length=1, max_length=4000), AfterValidator(_not_blank)]
    style: Literal["default", "simpler", "examples", "step_by_step"] = "default"


class SourceRef(BaseModel):
    tag: str  # "S1"
    kind: str  # resource | assignment | announcement | subject | session
    id: uuid.UUID
    title: str
    subject: str | None = None
    subject_id: uuid.UUID | None = None
    detail: str | None = None
    cited: bool = False


class MessageOut(BaseModel):
    id: uuid.UUID
    position: int
    role: AIMessageRole
    content: str
    sources: list[SourceRef] = []
    created_at: UtcOut


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ExchangeOut(BaseModel):
    conversation: ConversationOut
    user_message: MessageOut
    assistant_message: MessageOut




class SearchResult(SourceRef):
    excerpt: str
    rank: float


class SearchResponse(BaseModel):
    query: str
    intents: list[str]
    results: list[SearchResult]

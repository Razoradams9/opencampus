"""Provider-neutral interface. Academic features depend only on this."""

from dataclasses import dataclass, field
from typing import Literal, Protocol


@dataclass(frozen=True)
class ChatTurn:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class GenerationRequest:
    system: str  # stable operator instructions (cacheable)
    history: list[ChatTurn]  # earlier turns, oldest first
    user_blocks: list[str]  # the new user turn: [context block?, question]
    max_output_tokens: int


@dataclass
class GenerationResult:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    extra: dict = field(default_factory=dict)


class ProviderError(Exception):
    """The provider could not produce an answer. `code` is stable and safe to
    show; provider internals stay in the server log."""

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class ProviderRefusal(ProviderError):
    def __init__(self):
        super().__init__("ai_refused", "The assistant declined to answer this request.")


class LLMProvider(Protocol):
    name: str

    def generate(self, request: GenerationRequest) -> GenerationResult: ...

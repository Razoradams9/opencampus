"""Test doubles for the AI provider. Test-only: production never uses them."""

from app.ai.providers.base import GenerationRequest, GenerationResult, ProviderError


class ScriptedProvider:
    """Returns queued replies (or raises queued errors) and records every
    request, so tests can inspect exactly what would reach the model."""

    name = "scripted"

    def __init__(self):
        self.requests: list[GenerationRequest] = []
        self.queue: list = []

    def reply(self, *items):
        self.queue.extend(items)
        return self

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.requests.append(request)
        item = self.queue.pop(0) if self.queue else "Default scripted answer."
        if isinstance(item, ProviderError):
            raise item
        return GenerationResult(text=item, model="scripted-model", input_tokens=120, output_tokens=40)

    @property
    def last_prompt(self) -> str:
        r = self.requests[-1]
        return "\n".join([r.system, *[t.content for t in r.history], *r.user_blocks])

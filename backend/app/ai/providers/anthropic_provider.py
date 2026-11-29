"""Claude via the official Anthropic SDK.

Credentials come from the SDK's own environment variables (ANTHROPIC_API_KEY,
ANTHROPIC_AUTH_TOKEN, ...); OpenCampus never reads, stores or returns them.
"""

import logging

import anthropic

from app.ai.providers.base import GenerationRequest, GenerationResult, ProviderError, ProviderRefusal
from app.core.config import AISettings

log = logging.getLogger("opencampus.ai")

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: AISettings, client: anthropic.Anthropic | None = None):
        self._settings = settings
        self._client = client or anthropic.Anthropic(timeout=float(settings.timeout_seconds), max_retries=2)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        messages: list[dict] = [{"role": t.role, "content": t.content} for t in request.history]
        messages.append({"role": "user", "content": [{"type": "text", "text": block} for block in request.user_blocks]})
        params: dict = dict(
            model=self._settings.model,
            max_tokens=request.max_output_tokens,
            # Stable instructions first, cached; volatile context lives in the user turn.
            system=[{"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            output_config={"effort": self._settings.effort},
        )
        try:
            if self._settings.refusal_fallbacks:
                response = self._client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **params)
            else:
                response = self._client.messages.create(**params)
        except anthropic.AuthenticationError:
            log.error("AI provider rejected credentials")
            raise ProviderError("ai_misconfigured", "The AI service is not configured correctly. Please tell your administrator.") from None
        except (anthropic.PermissionDeniedError, anthropic.NotFoundError, anthropic.BadRequestError) as exc:
            log.error("AI provider rejected the request: %s", getattr(exc, "message", exc))
            raise ProviderError("ai_provider_error", "The AI service could not process this request.") from None
        except anthropic.RateLimitError:
            raise ProviderError("ai_busy", "The AI service is busy. Try again shortly.", retryable=True) from None
        except (anthropic.APITimeoutError, anthropic.APIConnectionError):
            raise ProviderError("ai_unreachable", "The AI service could not be reached. Try again shortly.", retryable=True) from None
        except anthropic.APIStatusError as exc:
            log.error("AI provider error %s", exc.status_code)
            raise ProviderError("ai_provider_error", "The AI service had a problem. Try again shortly.", retryable=exc.status_code >= 500) from None

        if response.stop_reason == "refusal":
            raise ProviderRefusal()
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if not text:
            raise ProviderError("ai_empty", "The AI service returned no answer. Try again.", retryable=True)
        if response.stop_reason == "max_tokens":
            text += "\n\n_(Answer cut short: it reached the length limit.)_"
        usage = response.usage
        return GenerationResult(
            text=text,
            model=response.model,
            input_tokens=(usage.input_tokens or 0) + (getattr(usage, "cache_read_input_tokens", 0) or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0),
            output_tokens=usage.output_tokens or 0,
        )

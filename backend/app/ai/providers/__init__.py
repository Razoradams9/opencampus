from functools import lru_cache

from app.ai.providers.base import LLMProvider
from app.core.config import get_settings


@lru_cache
def _build(provider: str) -> LLMProvider | None:
    if provider == "anthropic":
        from app.ai.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(get_settings().ai)
    return None


def get_provider() -> LLMProvider | None:
    """The configured provider, or None when AI is off. A FastAPI dependency,
    so tests can substitute a scripted provider; production never falls back
    to one."""
    return _build(get_settings().ai.provider)

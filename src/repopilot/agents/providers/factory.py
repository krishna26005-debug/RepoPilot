"""Build the configured provider from environment settings."""

from __future__ import annotations

from typing import Optional

from ...config import Settings, get_settings
from .base import ProviderError


def get_provider(settings: Optional[Settings] = None):
    settings = settings or get_settings()
    if settings.provider in ("", "none"):
        return None
    if settings.provider == "anthropic":
        from .anthropic_provider import AnthropicProvider
        return AnthropicProvider(model=settings.model)
    if settings.provider == "openai_compatible":
        from .openai_compatible import OpenAICompatibleProvider
        return OpenAICompatibleProvider(model=settings.model)
    raise ProviderError(f"unknown provider {settings.provider!r} (use none, anthropic or openai_compatible)")

"""Pluggable LLM providers selected by LLM_PROVIDER: anthropic | openai_compat | none (default)."""

from __future__ import annotations

from poshan.assistant.llm.base import LLMError, LLMProvider
from poshan.core.config import get_settings

__all__ = ["LLMError", "LLMProvider", "get_provider", "set_override"]

_override: LLMProvider | None = None


def set_override(p: LLMProvider | None) -> None:
    """Tests and the eval runner inject a mock provider here."""
    global _override
    _override = p


def get_provider() -> LLMProvider:
    if _override is not None:
        return _override
    name = get_settings().llm_provider.strip().lower()
    if name == "anthropic":
        from poshan.assistant.llm.anthropic import AnthropicProvider

        return AnthropicProvider()
    if name == "openai_compat":
        from poshan.assistant.llm.openai_compat import OpenAICompatProvider

        return OpenAICompatProvider()
    from poshan.assistant.llm.none import NoneProvider

    return NoneProvider()

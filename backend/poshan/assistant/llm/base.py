"""LLM provider interface. A provider only turns (system, user, JSON schema) into a JSON object; grounding,
validation and fallback live in assistant/service.py and assistant/guardrails.py."""

from __future__ import annotations

from typing import Any, Protocol


class LLMError(Exception):
    """The provider failed (not configured, timeout, HTTP error, refusal, invalid JSON)."""


class LLMProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def complete_json(self, system: str, user: str, schema: dict[str, Any], max_tokens: int = 1024) -> dict[str, Any]:
        ...

"""Anthropic Messages API provider (official SDK), with JSON-schema structured output.

One SDK retry, each attempt at most half of ANSWER_BUDGET_S; any failure raises LLMError and the caller falls
back to the templated answer. The SDK is imported lazily so it never loads unless this provider is chosen.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from poshan.assistant.llm.base import LLMError
from poshan.core.config import get_settings

_lock = threading.Lock()
_client: Any = None


def _get_client() -> Any:
    global _client
    with _lock:
        if _client is None:
            import anthropic

            s = get_settings()
            _client = anthropic.Anthropic(api_key=s.anthropic_api_key,
                                          timeout=min(s.llm_timeout_s, s.answer_budget_s / 2), max_retries=1)
        return _client


class AnthropicProvider:
    name = "anthropic"

    def available(self) -> bool:
        return bool(get_settings().anthropic_api_key)

    def complete_json(self, system: str, user: str, schema: dict[str, Any], max_tokens: int = 2048) -> dict[str, Any]:
        import anthropic

        s = get_settings()
        try:
            resp = _get_client().messages.create(
                model=s.anthropic_model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                # short, grounded answers: low effort keeps latency inside the 8 s budget
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.APITimeoutError as e:
            raise LLMError("anthropic: timeout") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("anthropic: connection error") from e
        except anthropic.RateLimitError as e:
            raise LLMError("anthropic: rate limited") from e
        except anthropic.AuthenticationError as e:
            raise LLMError("anthropic: authentication failed") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"anthropic: HTTP {e.status_code}") from e
        if resp.stop_reason == "refusal":
            raise LLMError("anthropic: refusal")
        if resp.stop_reason == "max_tokens":
            raise LLMError("anthropic: output truncated")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if not text:
            raise LLMError("anthropic: no text block")
        try:
            out = json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError("anthropic: invalid JSON") from e
        if not isinstance(out, dict):
            raise LLMError("anthropic: JSON is not an object")
        return out

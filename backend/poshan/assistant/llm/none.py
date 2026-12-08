"""The default provider: no LLM. The assistant answers from fixed templates filled with the retrieved
chunks and the child's own reason codes (see assistant/service.py: templated_answer)."""

from __future__ import annotations

from typing import Any

from poshan.assistant.llm.base import LLMError


class NoneProvider:
    name = "none"

    def available(self) -> bool:
        return True

    def complete_json(self, system: str, user: str, schema: dict[str, Any], max_tokens: int = 1024) -> dict[str, Any]:
        raise LLMError("none: templated answers only")

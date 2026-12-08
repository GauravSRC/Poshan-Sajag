"""OpenAI-compatible chat-completions provider (covers Gemini's OpenAI endpoint, Sarvam chat and OpenAI).

8 s timeout and one retry; the schema is given in the system prompt and the reply is validated by the
guardrails, so providers without strict schema support still work.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from poshan.assistant.llm.base import LLMError
from poshan.core.config import get_settings


def _url(base: str) -> str:
    base = base.rstrip("/")
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


def _strip_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    return t.strip()


class OpenAICompatProvider:
    name = "openai_compat"

    def available(self) -> bool:
        s = get_settings()
        return bool(s.openai_compat_base_url and s.openai_compat_model)

    def complete_json(self, system: str, user: str, schema: dict[str, Any], max_tokens: int = 1024) -> dict[str, Any]:
        s = get_settings()
        sys_prompt = system + "\n\nReply with one JSON object only, matching this JSON schema:\n" + json.dumps(schema)
        body = {"model": s.openai_compat_model, "max_tokens": max_tokens, "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user}]}
        headers = {"Authorization": f"Bearer {s.openai_compat_api_key}"} if s.openai_compat_api_key else {}
        last: Exception | None = None
        for _ in range(2):  # one retry
            try:
                with httpx.Client(timeout=httpx.Timeout(s.llm_timeout_s, connect=4.0)) as c:
                    r = c.post(_url(s.openai_compat_base_url), headers=headers, json=body)
                if r.status_code in (401, 403):
                    raise LLMError(f"openai_compat: authentication failed ({r.status_code})")
                if r.status_code == 429 or r.status_code >= 500:
                    last = LLMError(f"openai_compat: HTTP {r.status_code}")
                    continue
                if r.status_code >= 400:
                    raise LLMError(f"openai_compat: HTTP {r.status_code}")
                text = r.json()["choices"][0]["message"]["content"]
                out = json.loads(_strip_fence(text))
                if not isinstance(out, dict):
                    raise LLMError("openai_compat: JSON is not an object")
                return out
            except httpx.HTTPError as e:
                last = LLMError(f"openai_compat: {type(e).__name__}")
            except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
                raise LLMError("openai_compat: unexpected response") from e
        raise last or LLMError("openai_compat: failed")

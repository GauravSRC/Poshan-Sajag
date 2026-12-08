"""Demo-only failure switches, so the fallbacks can be shown live. In memory: a restart clears them.

Unavailable in production (the endpoints answer 404) and when DEMO_MODE is off.
"""

from __future__ import annotations

import threading

from poshan.core.config import get_settings

TOGGLES: dict[str, dict[str, str]] = {
    "llm_down": {"hi": "LLM बंद", "en": "LLM down"},
    "asr_down": {"hi": "आवाज़ पहचान बंद", "en": "Speech-to-text down"},
    "tts_down": {"hi": "बोलने की सेवा बंद", "en": "Text-to-speech down"},
    "model_unavailable": {"hi": "AI मॉडल उपलब्ध नहीं", "en": "Model unavailable (rules only)"},
    "slow_network": {"hi": "धीमा नेटवर्क (+2 सेकंड)", "en": "Added latency (+2 s)"},
    "api_offline": {"hi": "सर्वर बंद (503)", "en": "API offline (503)"},
}

_lock = threading.Lock()
_on: set[str] = set()


def enabled() -> bool:
    s = get_settings()
    return s.demo_mode and not s.is_production


def is_on(key: str) -> bool:
    return enabled() and key in _on


def set_toggle(key: str, value: bool) -> None:
    if key not in TOGGLES:
        raise KeyError(key)
    with _lock:
        if value:
            _on.add(key)
        else:
            _on.discard(key)


def state() -> dict[str, bool]:
    return {k: k in _on for k in TOGGLES}


def reset() -> None:
    with _lock:
        _on.clear()

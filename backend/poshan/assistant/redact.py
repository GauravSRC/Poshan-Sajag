"""PII redaction for anything sent to an LLM or written to the assistant log.

The LLM receives only: the pseudonymous child ID, age in months, sex, z-scores, tier, reason codes and the
current action rule. Names, phone numbers, Aadhaar-like numbers and exact dates are removed from free text.
"""

from __future__ import annotations

import re
from typing import Any

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
AADHAAR = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")
DATE = re.compile(r"(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}(?!\d)|(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
LONG_DIGITS = re.compile(r"(?<!\d)\d{8,}(?!\d)")


def redact_text(text: str, names: list[str] | None = None) -> str:
    out = EMAIL.sub("[email]", text)
    out = PHONE.sub("[phone]", out)
    out = AADHAAR.sub("[id]", out)
    out = DATE.sub("[date]", out)
    out = LONG_DIGITS.sub("[number]", out)
    for n in sorted({n for n in (names or []) if n and len(n.strip()) >= 2}, key=len, reverse=True):
        out = re.sub(rf"(?<![\wऀ-ॿ]){re.escape(n.strip())}(?![\wऀ-ॿ])", "[बच्चा]", out,
                     flags=re.IGNORECASE)
    return out


def child_context(assessment: dict[str, Any], header: dict[str, Any], action: dict[str, Any] | None) -> dict[str, Any]:
    """The only child facts an LLM may see."""
    latest = assessment.get("latest") or {}
    return {
        "child_id": header.get("id"),
        "age_months": header.get("age_months"),
        "sex": header.get("sex"),
        "tier": assessment.get("tier"),
        "status": assessment.get("status"),
        "safety_codes": assessment.get("safety_codes") or [],
        "risk_word": assessment.get("risk_word"),
        "reason_codes": [r.get("code") for r in assessment.get("reasons") or []],
        "reasons_hi": [r.get("hi") for r in assessment.get("reasons") or []],
        "z": {k: latest.get(k) for k in ("whz", "waz", "haz") if latest.get(k) is not None},
        "muac_mm": latest.get("muac_mm"),
        "action_rule": action.get("rule_id") if action else None,
        "action_hi": action.get("text_hi") if action else None,
    }


def names_of(header: dict[str, Any]) -> list[str]:
    keys = ("name_hi", "name_en", "mother", "father", "father_hi", "surname")
    full = [str(header[k]) for k in keys if header.get(k)]
    parts = [p for n in full for p in n.split() if len(p) >= 3 and p.lower() not in _HONORIFICS]
    return full + parts


_HONORIFICS = {"devi", "kumar", "kumari", "देवी", "कुमार", "कुमारी", "baby", "of", "smt", "shri", "श्री", "श्रीमती"}

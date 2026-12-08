"""PII detection for logs and free-text input: phone numbers, e-mail addresses and Aadhaar-like numbers.

A 12-digit number counts as Aadhaar-like only when its Verhoeff check digit is valid. Aadhaar numbers are
never stored: free-text fields that contain one are rejected.
"""

from __future__ import annotations

import re

_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5), (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7), (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3), (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4), (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7), (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)

_DEVA = str.maketrans("०१२३४५६७८९", "0123456789")
TWELVE = re.compile(r"(?<![0-9])[0-9]{4}[ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])")
PHONE = re.compile(r"(?<![0-9])(?:\+?91[\s-]?)?[6-9][0-9]{9}(?![0-9])")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

AADHAAR_MESSAGE = "आधार नंबर न लिखें — इसे हटाकर फिर भेजें। / Do not enter Aadhaar numbers; remove it and send again."


def verhoeff_ok(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def has_aadhaar(text: str) -> bool:
    plain = text.translate(_DEVA)
    return any(verhoeff_ok(re.sub(r"[ -]", "", m.group())) for m in TWELVE.finditer(plain))


def scrub(text: str) -> str:
    out = EMAIL.sub("[email]", text)
    out = TWELVE.sub(lambda m: "[id]" if verhoeff_ok(re.sub(r"[ -]", "", m.group())) else m.group(), out)
    return PHONE.sub("[phone]", out)


def reject_aadhaar(value: str | None) -> str | None:
    """Pydantic validator body for free-text fields."""
    if value is not None and has_aadhaar(value):
        raise ValueError(AADHAAR_MESSAGE)
    return value

"""Numeric grounding: every number in a generated answer must come from the material the model was given
(retrieved protocol chunks and the child's own record). Anything else means the answer is discarded.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from poshan.voice import numparse_hi

_DIGITS = re.compile(r"\d+(?:\.\d+)?")
_DEVA = str.maketrans("०१२३४५६७८९", "0123456789")
_INDIAN_COMMA = re.compile(r"(?<=\d),(?=\d{2,3}(?!\d))")
# "एक" (one / a) and "दो" (two / give) are ordinary Hindi words, so spoken numbers are checked from three up
_MIN_WORD_NUMBER = 3
_UNIT_FACTORS = {"kg": 1000.0, "g": 0.001, "cm": 10.0, "mm": 0.1}


def digit_numbers(text: str) -> list[float]:
    plain = _INDIAN_COMMA.sub("", text.translate(_DEVA))
    return [float(m) for m in _DIGITS.findall(plain)]


def word_numbers(text: str) -> list[tuple[float, str | None]]:
    return [(q.value, q.unit) for q in numparse_hi.quantities(text) if q.value >= _MIN_WORD_NUMBER]


def allowed_numbers(sources: Iterable[str]) -> set[float]:
    out: set[float] = set()
    for text in sources:
        found: list[tuple[float, str | None]] = [(v, None) for v in digit_numbers(text)]
        found += [(q.value, q.unit) for q in numparse_hi.quantities(text)]
        for value, unit in found:
            out.add(round(value, 3))
            out.add(round(value, 1))  # a z-score of -2.34 may be read as 2.3
            if unit is not None and unit in _UNIT_FACTORS:
                out.add(round(value * _UNIT_FACTORS[unit], 3))
    return out


def ungrounded_numbers(answer: str, sources: Iterable[str]) -> list[float]:
    allowed = allowed_numbers(sources)
    bad: list[float] = []
    for value in digit_numbers(answer):
        if round(value, 3) not in allowed:
            bad.append(value)
    for value, unit in word_numbers(answer):
        converted = round(value * _UNIT_FACTORS[unit], 3) if unit is not None and unit in _UNIT_FACTORS else None
        if round(value, 3) not in allowed and converted not in allowed:
            bad.append(value)
    return sorted(set(bad))

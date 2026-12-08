"""Digit heaping and per-centre data-quality score.

Weights read to 0.1 kg should end in .0 or .5 about 20% of the time. A centre where far more
readings end that way is probably rounding the scale reading, which hides real weight change.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

EXPECTED_SHARE = 0.20
FLAG_SHARE = 0.40
MIN_READINGS = 20

WEIGHTS = {"block": 1.0, "warn": 0.5, "missing_height": 0.25}
HEAPING_WEIGHT = 0.5


def ends_in_0_or_5(weight_kg: float) -> bool:
    return round(weight_kg * 10) % 5 == 0


def heaping_share(weights: Iterable[float]) -> float | None:
    ws = [w for w in weights if w is not None and w > 0]
    if not ws:
        return None
    return sum(1 for w in ws if ends_in_0_or_5(w)) / len(ws)


@dataclass(frozen=True)
class CentreDQ:
    n: int
    heaping_share: float | None
    heaping_flag: bool
    issue_rate: float
    score: float

    def as_dict(self) -> dict[str, object]:
        return {
            "n": self.n,
            "heaping_share": None if self.heaping_share is None else round(self.heaping_share, 3),
            "heaping_flag": self.heaping_flag,
            "issue_rate": round(self.issue_rate, 4),
            "score": round(self.score, 1),
        }


def centre_dq(rows: Iterable[tuple[float | None, float | None, str]]) -> CentreDQ:
    """rows: (weight_kg, height_cm, dq_status) for the centre's last-90-day measurements.

    score = 100 x (1 - weighted issue rate - heaping penalty), where the heaping penalty is
    0.5 x the excess of the .0/.5 share over the expected 20%.
    """
    rows = list(rows)
    n = len(rows)
    if n == 0:
        return CentreDQ(0, None, False, 0.0, 100.0)
    total = 0.0
    for _w, h, status in rows:
        if status in WEIGHTS:
            total += WEIGHTS[status]
        if h is None:
            total += WEIGHTS["missing_height"]
    issue_rate = total / n
    share = heaping_share(w for w, _h, _s in rows if w is not None)
    flag = share is not None and n >= MIN_READINGS and share > FLAG_SHARE
    penalty = HEAPING_WEIGHT * max(0.0, (share or 0.0) - EXPECTED_SHARE)
    score = max(0.0, min(100.0, 100.0 * (1.0 - issue_rate - penalty)))
    return CentreDQ(n, share, flag, issue_rate, score)

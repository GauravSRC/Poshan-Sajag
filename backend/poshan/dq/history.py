"""Screen a child's measurement history in date order with the DQ guard.

A reading is *valid* (usable for features and outcome labels) when it is not blocked and was not
superseded by a re-measure within a few days.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from poshan.dq.guard import DQResult, PriorReading, Reading, check

SUPERSEDE_DAYS = 3


@dataclass
class Screened:
    reading: Reading
    result: DQResult
    superseded: bool
    ref: object = None

    @property
    def valid(self) -> bool:
        return self.result.status != "block" and not self.superseded


def screen(
    sex: str, dob: date, readings: Sequence[Reading], today: date, refs: Sequence[object] | None = None
) -> list[Screened]:
    order = sorted(range(len(readings)), key=lambda i: readings[i].on)
    accepted: list[PriorReading] = []
    out: list[Screened] = []
    for pos, i in enumerate(order):
        r = readings[i]
        res = check(sex, dob, r, accepted, today)
        nxt = readings[order[pos + 1]] if pos + 1 < len(order) else None
        superseded = nxt is not None and 0 <= (nxt.on - r.on).days <= SUPERSEDE_DAYS and res.status != "ok"
        out.append(Screened(r, res, superseded, None if refs is None else refs[i]))
        if res.status != "block" and not superseded:
            accepted.append(PriorReading(r.on, r.weight_kg, r.height_cm))
    return out

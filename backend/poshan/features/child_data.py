"""Plain-Python Child-360 record used by both the offline pipeline and the runtime API.

The pipeline fills it from linked parquet exports; the API fills it from database rows. Feature
computation, safety rules and explanations only ever see this structure, so training and serving
cannot drift apart.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from poshan.growth.zscores import ZScores, nutrition_status, zscores


@dataclass
class Measurement:
    mid: str
    on: date
    weight_kg: float | None
    height_cm: float | None
    muac_mm: float | None = None
    oedema: bool = False
    status: str = "ok"                 # DQ status: ok | warn | block
    superseded_on: date | None = None  # date of the re-measure that replaced this reading
    dq_codes: list[str] = field(default_factory=list)
    confirmed: bool = False            # worker re-checked and confirmed a warned reading
    z: ZScores | None = None

    def valid_at(self, as_of: date) -> bool:
        if self.on > as_of or self.status == "block" or self.pending:
            return False
        return self.superseded_on is None or self.superseded_on > as_of

    @property
    def valid(self) -> bool:
        return self.status != "block" and not self.pending and self.superseded_on is None

    @property
    def pending(self) -> bool:
        """A warned reading the worker has neither re-measured nor confirmed is not used yet."""
        return self.status == "warn" and not self.confirmed

    @property
    def whz(self) -> float | None:
        return self.z.whz if self.z else None


@dataclass
class ChildData:
    child_id: str
    awc: str
    sex: str
    dob: date
    lbw: bool | None = None
    birth_weight: float | None = None
    measurements: list[Measurement] = field(default_factory=list)
    thr: list[tuple[date, bool]] = field(default_factory=list)            # (cycle date, collected)
    hcm_dates: list[date] = field(default_factory=list)                   # sorted attendance days
    hcm_present: list[bool] = field(default_factory=list)
    illness: list[tuple[date, str]] = field(default_factory=list)         # (report date, type)
    vaccines: list[tuple[date, date | None]] = field(default_factory=list)  # (due, given)
    household: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    sources: dict[str, list[str]] = field(default_factory=dict)

    def compute_z(self) -> None:
        for m in self.measurements:
            if m.z is None:
                m.z = zscores(self.sex, self.dob, m.on, m.weight_kg, m.height_cm, m.muac_mm, m.oedema)

    def sort(self) -> None:
        self.measurements.sort(key=lambda m: (m.on, m.mid))
        self.thr.sort()
        self.illness.sort()
        if self.hcm_dates:
            pairs = sorted(zip(self.hcm_dates, self.hcm_present, strict=True))
            self.hcm_dates = [d for d, _ in pairs]
            self.hcm_present = [p for _, p in pairs]

    def age_months(self, on: date) -> float:
        return (on - self.dob).days / 30.4375

    def valid_measurements(self, as_of: date) -> list[Measurement]:
        return [m for m in self.measurements if m.valid_at(as_of)]

    def latest_valid(self, as_of: date) -> Measurement | None:
        ms = self.valid_measurements(as_of)
        return ms[-1] if ms else None

    def status_at(self, as_of: date) -> str | None:
        m = self.latest_valid(as_of)
        if m is None or m.z is None:
            return None
        return nutrition_status(m.z.whz, m.muac_mm, m.oedema, m.z.age_months)

    def hcm_window(self, start: date, end: date) -> tuple[int, int]:
        """(days present, working days recorded) in [start, end)."""
        i, j = bisect_left(self.hcm_dates, start), bisect_left(self.hcm_dates, end)
        days = j - i
        return sum(self.hcm_present[i:j]), days

    def absent_streak(self, before: date) -> int:
        """Consecutive recorded working days absent, ending the day before `before`."""
        j = bisect_right(self.hcm_dates, before) - 1
        if j >= 0 and self.hcm_dates[j] == before:
            j -= 1
        n = 0
        while j >= 0 and not self.hcm_present[j]:
            n += 1
            j -= 1
        return n

"""Point-in-time features for the 60-day forecaster.

Every feature at `as_of` uses only information known on that day: measurements taken on or before it
(and not yet superseded), THR cycles already due, illness *reports* already filed, attendance already
logged. Sex and the synthetic social group are never features.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from poshan.features.child_data import ChildData, Measurement
from poshan.growth.velocity import Point, flat_weight_span, slope_per_30d, velocity_ratio
from poshan.growth.zscores import nutrition_status

FEATURES: list[str] = [
    "whz", "waz", "haz", "muacz", "muac_mm",
    "whz_slope_60", "whz_slope_120",
    "wt_velocity_ratio", "months_flat",
    "thr_missed_3", "thr_missed_consecutive",
    "hcm_attendance_4w",
    "days_since_illness", "illness_since_measure",
    "lbw", "vaccines_overdue",
    "hh_size", "sibling_sam", "migration",
    "month_sin", "month_cos", "monsoon",
    "age_months",
    "dq_issues_120d", "days_since_measure",
]

# Computed for monitoring/drift but not model inputs: with ~12 months of history an out-of-time split
# leaves later calendar months unseen in training, so month position would be extrapolated.
NOT_MODEL_INPUTS = {"month_sin", "month_cos"}
MODEL_FEATURES: list[str] = [f for f in FEATURES if f not in NOT_MODEL_INPUTS]

# +1: higher value can never lower risk; -1: higher value can never raise risk.
MONOTONE: dict[str, int] = {
    "whz": -1, "waz": -1, "muacz": -1, "muac_mm": -1,
    "whz_slope_60": -1, "whz_slope_120": -1, "wt_velocity_ratio": -1,
    "months_flat": 1, "thr_missed_3": 1, "thr_missed_consecutive": 1, "days_since_illness": -1,
    "illness_since_measure": 1,
    "sibling_sam": 1, "lbw": 1, "migration": 1,
}

NO_ILLNESS_DAYS = 365.0
# Growth monitoring is monthly, so "~2 month" and "~4 month" slopes use 75- and 135-day windows
# (a strict 60-day window often holds a single reading).
SLOPE_SHORT_DAYS = 75
SLOPE_LONG_DAYS = 135
MIN_MEASUREMENTS_120D = 2
LATEST_Z_DAYS = 120


@dataclass
class Snapshot:
    child_id: str
    as_of: date
    eligible: bool
    reason: str
    features: dict[str, float] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)

    def vector(self) -> list[float]:
        return [self.features.get(f, math.nan) for f in FEATURES]


def _nan(x: float | None) -> float:
    return math.nan if x is None else float(x)


def eligibility(cd: ChildData, as_of: date) -> tuple[bool, str]:
    age = cd.age_months(as_of)
    if age < 6 or age >= 60:
        return False, "age_out_of_range"
    status = cd.status_at(as_of)
    if status in ("MAM", "SAM"):
        return False, "already_mam_sam"
    recent = [m for m in cd.valid_measurements(as_of) if (as_of - m.on).days <= 120 and m.z and m.z.whz is not None]
    if len(recent) < MIN_MEASUREMENTS_120D:
        return False, "insufficient_history"
    return True, "ok"


def compute(cd: ChildData, as_of: date) -> Snapshot:
    """Features plus the raw context values the Hindi explanations are filled from."""
    ok, reason = eligibility(cd, as_of)
    ms: list[Measurement] = cd.valid_measurements(as_of)
    last = ms[-1] if ms else None
    f: dict[str, float] = {}
    ctx: dict[str, Any] = {}

    def latest_z(attr: str) -> float | None:
        # latest available value within the window: a reading without height still updates WAZ, and an
        # older WHZ is better than a missing one (days_since_measure tells the model how fresh it is)
        for m in reversed(ms):
            if (as_of - m.on).days > LATEST_Z_DAYS:
                break
            v = getattr(m.z, attr) if m.z is not None else None
            if v is not None:
                return float(v)
        return None

    f["whz"] = _nan(latest_z("whz"))
    f["waz"] = _nan(latest_z("waz"))
    f["haz"] = _nan(latest_z("haz"))
    f["muacz"] = _nan(latest_z("muacz"))
    # absolute MUAC too: the case definition uses a fixed 125 mm cut-off, which falls at a different
    # z-score for girls and boys and for younger and older children
    recent_muac = [m.muac_mm for m in ms if m.muac_mm is not None and (as_of - m.on).days <= LATEST_Z_DAYS]
    f["muac_mm"] = float(recent_muac[-1]) if recent_muac else math.nan
    ctx["muac_mm"] = recent_muac[-1] if recent_muac else None

    def slope(days: int) -> float | None:
        pts = [(m.on, m.z.whz) for m in ms if m.z and m.z.whz is not None and (as_of - m.on).days <= days]
        return slope_per_30d(pts)

    f["whz_slope_60"] = _nan(slope(SLOPE_SHORT_DAYS))
    f["whz_slope_120"] = _nan(slope(SLOPE_LONG_DAYS))
    pts = [Point(m.on, m.weight_kg, m.z.whz if m.z else None, m.z.waz if m.z else None) for m in ms
           if (as_of - m.on).days <= 180]
    months_flat, flat_w = flat_weight_span(pts)
    f["months_flat"] = months_flat
    f["wt_velocity_ratio"] = _nan(velocity_ratio(cd.sex, cd.dob, pts))
    ctx["flat_weight"] = flat_w
    ctx["months_flat"] = months_flat
    recent_whz = [(m.on, m.z.whz) for m in ms if m.z and m.z.whz is not None and (as_of - m.on).days <= 120]
    if recent_whz:
        ctx["whz_from"], ctx["whz_to"] = round(recent_whz[0][1], 1), round(recent_whz[-1][1], 1)

    # THR: last three cycles already due, for children 6-36 months
    age = cd.age_months(as_of)
    cycles = [c for c in cd.thr if c[0] <= as_of][-3:]
    if 6 <= age <= 36 and cycles:
        missed = sum(1 for _, got in cycles if not got)
        f["thr_missed_3"] = float(missed)
        consecutive = 0
        for _, got in reversed(cycles):
            if got:
                break
            consecutive += 1
        f["thr_missed_consecutive"] = float(consecutive)
        ctx["thr_missed_recent"] = consecutive
        ctx["thr_missed_3"] = missed
    else:
        f["thr_missed_3"] = 0.0
        f["thr_missed_consecutive"] = 0.0

    # Hot-cooked meal attendance, 3-6 years
    if age >= 36:
        present, days = cd.hcm_window(as_of - timedelta(days=28), as_of)
        f["hcm_attendance_4w"] = present / days if days else math.nan
        ctx["attendance_pct"] = round(100 * present / days) if days else None
        ctx["absent_streak"] = cd.absent_streak(as_of)
    else:
        f["hcm_attendance_4w"] = math.nan

    reports = [r for r in cd.illness if r[0] <= as_of]
    if reports:
        d, kind = reports[-1]
        f["days_since_illness"] = float(min(NO_ILLNESS_DAYS, (as_of - d).days))
        ctx["illness_type"], ctx["illness_days"] = kind, (as_of - d).days
        # an illness reported after the last weighing has not shown up in growth data yet
        f["illness_since_measure"] = 1.0 if last is not None and d >= last.on and (as_of - d).days <= 45 else 0.0
    else:
        f["days_since_illness"] = NO_ILLNESS_DAYS
        f["illness_since_measure"] = 0.0

    f["lbw"] = float(bool(cd.lbw)) if cd.lbw is not None else math.nan
    ctx["birth_weight"] = cd.birth_weight
    f["vaccines_overdue"] = float(sum(1 for due, given in cd.vaccines
                                      if due + timedelta(days=28) <= as_of and (given is None or given > as_of)))
    hh = cd.household or {}
    f["hh_size"] = _nan(hh.get("size"))
    f["sibling_sam"] = float(bool(hh.get("sibling_sam")))
    f["migration"] = float(bool(hh.get("migration")))
    ctx["sibling_relation_hi"] = hh.get("sibling_relation_hi")
    ctx["sibling_relation_en"] = hh.get("sibling_relation_en")
    ctx["sibling_sam_year"] = hh.get("sibling_sam_year")

    ang = 2 * math.pi * (as_of.month - 1) / 12
    f["month_sin"], f["month_cos"] = round(math.sin(ang), 6), round(math.cos(ang), 6)
    f["monsoon"] = 1.0 if as_of.month in (7, 8, 9) else 0.0
    f["age_months"] = round(age, 2)
    f["dq_issues_120d"] = float(sum(1 for m in cd.measurements if m.on <= as_of and (as_of - m.on).days <= 120
                                    and m.status != "ok"))
    f["days_since_measure"] = float((as_of - last.on).days) if last else math.nan
    return Snapshot(cd.child_id, as_of, ok, reason, f, ctx)


def onset_after(cd: ChildData, as_of: date, horizon_days: int = 60) -> date | None:
    """First validated MAM/SAM measurement in (as_of, as_of + horizon] (outcome label; hindsight)."""
    for m in cd.measurements:
        if (as_of < m.on <= as_of + timedelta(days=horizon_days) and m.valid and m.z is not None
                and nutrition_status(m.z.whz, m.muac_mm, m.oedema, m.z.age_months) in ("MAM", "SAM")):
            return m.on
    return None

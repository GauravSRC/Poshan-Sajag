"""WHO 2006 growth-standard z-scores via the `anthro` package, plus helpers built on the same tables.

- `zscores()` wraps `anthro.compute` (day-indexed WHO igrowup tables, restricted LMS with SD23).
- `value_at_z()` is the exact inverse of that LMS formula and is used by the synthetic generator,
  so generated weights/lengths round-trip to the intended z-scores.
- `nutrition_status()` applies the WHO 2023 wasting definitions (ages 6-59 months).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

import anthro

DAYS_PER_MONTH = 30.4375
MAX_AGE_DAYS_WHO = 1826
TABLE_DIR = Path(anthro.__file__).resolve().parent / "data"

# Plausibility cut-offs (WHO igrowup flags) as specified for this product.
FLAG_LIMITS = {
    "whz": (-5.0, 5.0),
    "haz": (-6.0, 6.0),
    "waz": (-6.0, 5.0),
    "muacz": (-5.0, 5.0),
}

Indicator = Literal["wfa", "lhfa", "wfl", "wfh", "acfa"]
Status = Literal["SAM", "MAM", "normal"]


@dataclass(frozen=True)
class ZScores:
    age_days: int | None
    age_months: float | None
    waz: float | None
    haz: float | None
    whz: float | None
    muacz: float | None
    flags: dict[str, bool] = field(default_factory=dict)

    @property
    def any_flag(self) -> bool:
        return any(self.flags.values())

    def as_dict(self) -> dict[str, object]:
        return {
            "age_days": self.age_days,
            "age_months": self.age_months,
            "waz": self.waz,
            "haz": self.haz,
            "whz": self.whz,
            "muacz": self.muacz,
            "flags": dict(self.flags),
        }


def _flag(name: str, z: float | None) -> bool:
    if z is None:
        return False
    lo, hi = FLAG_LIMITS[name]
    return z < lo or z > hi


def age_in_days(dob: date, on: date) -> int:
    return (on - dob).days


def age_in_months(dob: date, on: date) -> float:
    return (on - dob).days / DAYS_PER_MONTH


def zscores(
    sex: str,
    dob: date,
    measured: date,
    weight_kg: float | None = None,
    height_cm: float | None = None,
    muac_mm: float | None = None,
    oedema: bool = False,
) -> ZScores:
    """Compute WAZ, HAZ, WHZ and MUAC-for-age z for one measurement."""
    days = (measured - dob).days
    if days < 0:
        return ZScores(days, None, None, None, None, None, {})
    params: dict[str, object] = {"sex": sex, "age_days": days, "oedema": oedema}
    if weight_kg:
        params["weight_kg"] = float(weight_kg)
    if height_cm:
        params["height_cm"] = float(height_cm)
    if muac_mm:
        params["muac_mm"] = float(muac_mm)
    r = anthro.compute(params)

    def _get(key: str) -> float | None:
        v = r.get(key)
        return None if v is None else round(float(v), 3)

    waz, haz, whz, muacz = _get("z_wfa"), _get("z_lhfa"), _get("z_wflh"), _get("z_acfa")
    flags = {"waz": _flag("waz", waz), "haz": _flag("haz", haz), "whz": _flag("whz", whz), "muacz": _flag("muacz", muacz)}
    return ZScores(days, round(days / DAYS_PER_MONTH, 2), waz, haz, whz, muacz, flags)


def nutrition_status(
    whz: float | None, muac_mm: float | None, oedema: bool, age_months: float | None
) -> Status | None:
    """WHO 2023 wasting classification for children 6-59 months.

    Severe: WHZ < -3 and/or MUAC < 115 mm and/or bilateral pitting oedema.
    Moderate: -3 <= WHZ < -2 and/or 115 <= MUAC < 125 mm.
    Returns None when there is nothing to classify on.
    """
    if oedema:
        return "SAM"
    if whz is None and muac_mm is None:
        return None
    use_muac = muac_mm is not None and (age_months is None or 6 <= age_months < 60)
    if (whz is not None and whz < -3) or (use_muac and muac_mm is not None and muac_mm < 115):
        return "SAM"
    if (whz is not None and whz < -2) or (use_muac and muac_mm is not None and muac_mm < 125):
        return "MAM"
    return "normal"


# ---------------------------------------------------------------------------
# LMS inverse over the same tables anthro uses (for the synthetic generator).
# ---------------------------------------------------------------------------


@cache
def _table(indicator: str) -> dict[str, dict[float, tuple[float, float, float]]]:
    raw = json.loads((TABLE_DIR / f"day_{indicator}.json").read_text(encoding="utf-8"))
    out: dict[str, dict[float, tuple[float, float, float]]] = {}
    for sex in ("M", "F"):
        t = raw[sex]
        out[sex] = {
            round(float(k), 4): (float(lv), float(mv), float(sv))
            for k, lv, mv, sv in zip(t["i"], t["l"], t["m"], t["s"], strict=True)
        }
    return out


def lms_row(indicator: Indicator, sex: str, key: float) -> tuple[float, float, float] | None:
    tbl = _table(indicator)[sex.upper()[0]]
    if indicator in ("wfl", "wfh"):
        k = round(round(key / 0.1) * 0.1, 4)
        for delta in (0.0, 0.1, -0.1, 0.2, -0.2):
            row = tbl.get(round(k + delta, 4))
            if row is not None:
                return row
        return None
    return tbl.get(round(key))


def _lms_value(L: float, M: float, S: float, z: float) -> float:
    if abs(L) < 1e-10:
        return M * math.exp(S * z)
    return M * math.pow(1 + L * S * z, 1 / L)


def value_at_z(indicator: Indicator, sex: str, key: float, z: float) -> float | None:
    """Inverse of anthro's restricted LMS (with SD23 extension beyond +/-3 SD)."""
    row = lms_row(indicator, sex, key)
    if row is None:
        return None
    L, M, S = row
    if -3 <= z <= 3:
        return _lms_value(L, M, S, z)
    if z > 3:
        sd3, sd2 = _lms_value(L, M, S, 3), _lms_value(L, M, S, 2)
        return sd3 + (z - 3) * (sd3 - sd2)
    sd3n, sd2n = _lms_value(L, M, S, -3), _lms_value(L, M, S, -2)
    return sd3n + (z + 3) * (sd2n - sd3n)


def weight_for_whz(sex: str, age_days: int, stature_cm: float, whz: float) -> float | None:
    """Weight (kg) that gives the requested WHZ, choosing the table the way anthro does."""
    indicator: Indicator = "wfl" if age_days < 730 else "wfh"
    w = value_at_z(indicator, sex, stature_cm, whz)
    if w is None:
        other: Indicator = "wfh" if indicator == "wfl" else "wfl"
        w = value_at_z(other, sex, stature_cm, whz)
    return w


def stature_for_haz(sex: str, age_days: int, haz: float) -> float:
    """Length (<730 d) or height (>=730 d) for a HAZ; extrapolated gently past 60 months."""
    if age_days <= MAX_AGE_DAYS_WHO:
        v = value_at_z("lhfa", sex, age_days, haz)
        assert v is not None
        return v
    base = value_at_z("lhfa", sex, MAX_AGE_DAYS_WHO, haz)
    assert base is not None
    return base + (age_days - MAX_AGE_DAYS_WHO) / DAYS_PER_MONTH * 0.55


def expected_weight_gain(sex: str, age_days_from: int, age_days_to: int, waz_from: float) -> float | None:
    """WHO-expected gain (kg) if the child kept its weight-for-age z between two ages."""
    a = value_at_z("wfa", sex, min(age_days_from, MAX_AGE_DAYS_WHO), waz_from)
    b = value_at_z("wfa", sex, min(age_days_to, MAX_AGE_DAYS_WHO), waz_from)
    if a is None or b is None:
        return None
    return b - a

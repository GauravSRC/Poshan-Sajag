"""Layer 1: deterministic safety rules (WHO 2023), evaluated before any model.

The thresholds live in rules.json, which the offline app ships unchanged, so the phone and the API
classify a reading identically. A rule result can never be lowered by the forecaster.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).with_name("rules.json")


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    return data


def tier_meta(tier_id: str) -> dict[str, Any]:
    for t in rules()["tiers"]:
        if t["id"] == tier_id:
            return dict(t)
    raise KeyError(tier_id)


@dataclass
class SafetyResult:
    status: str | None              # SAM | MAM | normal | None (nothing to classify on / out of age range)
    u6_flag: bool = False           # infant under 6 months needing same-day medical assessment
    codes: list[str] = field(default_factory=list)

    @property
    def tier(self) -> str | None:
        if self.status == "SAM":
            return "sam"
        if self.u6_flag:
            return "u6"
        if self.status == "MAM":
            return "mam"
        return None


def classify(age_months: float | None, whz: float | None, waz: float | None, muac_mm: float | None,
             oedema: bool) -> SafetyResult:
    """Classify one validated reading. Age in completed months (fractional)."""
    r = rules()
    w = r["wasting"]
    u6 = r["infant_u6"]
    if age_months is None:
        return SafetyResult(None)
    if age_months < u6["age_months_lt"]:
        codes = []
        if oedema and u6["oedema"]:
            codes.append("U6_OEDEMA")
        if whz is not None and whz < u6["whz_lt"]:
            codes.append("U6_WHZ")
        if waz is not None and waz < u6["waz_lt"]:
            codes.append("U6_WAZ")
        return SafetyResult("normal" if not codes else None, u6_flag=bool(codes), codes=codes)
    if not (w["age_months"]["min"] <= age_months < w["age_months"]["max_exclusive"]):
        return SafetyResult(None)
    sam, mam = w["sam"], w["mam"]
    codes = []
    if oedema and sam["oedema"]:
        codes.append("SAM_OEDEMA")
    if whz is not None and whz < sam["whz_lt"]:
        codes.append("SAM_WHZ")
    if muac_mm is not None and muac_mm < sam["muac_mm_lt"]:
        codes.append("SAM_MUAC")
    if codes:
        return SafetyResult("SAM", codes=codes)
    if whz is not None and whz < mam["whz_lt"]:
        codes.append("MAM_WHZ")
    if muac_mm is not None and muac_mm < mam["muac_mm_lt"]:
        codes.append("MAM_MUAC")
    if codes:
        return SafetyResult("MAM", codes=codes)
    if whz is None and muac_mm is None:
        return SafetyResult(None)
    return SafetyResult("normal")


def attendance_signal(age_months: float, absent_streak: int) -> bool:
    a = rules()["attention"]
    return (a["hcm_age_months_min"] <= age_months < a["hcm_age_months_max_exclusive"]
            and absent_streak >= a["hcm_absent_streak_days"])

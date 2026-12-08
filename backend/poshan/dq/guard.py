"""Measurement data-quality guard.

Every new reading is checked before it can change a child's tier:
- `block`: excluded from risk scoring until confirmed or corrected (implausible / impossible values)
- `warn`:  kept, but a re-measure is requested ("दोबारा तौलें")
- `ok`

Safety first: a reading that, taken at face value, would make the child SAM is never silently
dropped. It is flagged `confirm_today` so it lands on today's list for a same-day re-check.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

from poshan.growth.zscores import ZScores, expected_weight_gain, nutrition_status, zscores

Severity = Literal["ok", "warn", "block"]
IssueSeverity = Literal["info", "warn", "block"]

WEIGHT_DROP_PCT = -0.10
WEIGHT_JUMP_PCT = 0.12   # net of the WHO-expected gain for the interval
CHANGE_WINDOW_DAYS = 35
LENGTH_DECREASE_CM = 1.5
MAX_AGE_MONTHS = 72


@lru_cache(maxsize=1)
def messages() -> dict[str, dict[str, str]]:
    path = Path(__file__).with_name("messages_hi.yaml")
    data: dict[str, dict[str, str]] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


@dataclass(frozen=True)
class Reading:
    on: date
    weight_kg: float | None = None
    height_cm: float | None = None
    muac_mm: float | None = None
    oedema: bool = False


@dataclass(frozen=True)
class PriorReading:
    on: date
    weight_kg: float | None
    height_cm: float | None


@dataclass
class Issue:
    code: str
    severity: IssueSeverity
    params: dict[str, Any] = field(default_factory=dict)

    def message(self, lang: str = "hi") -> str:
        tpl = messages().get(self.code, {}).get(lang, self.code)
        try:
            return tpl.format(**self.params)
        except (KeyError, IndexError):
            return tpl

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "params": self.params,
            "message_hi": self.message("hi"),
            "message_en": self.message("en"),
        }


@dataclass
class DQResult:
    status: Severity
    issues: list[Issue]
    z: ZScores
    would_be_sam: bool
    suggested: dict[str, float] | None = None

    @property
    def confirm_today(self) -> bool:
        """Suspicious reading that would mean SAM: keep it, re-check today."""
        return self.would_be_sam and self.status != "ok"

    @property
    def codes(self) -> list[str]:
        return [i.code for i in self.issues]

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "issues": [i.as_dict() for i in self.issues],
            "z": self.z.as_dict(),
            "would_be_sam": self.would_be_sam,
            "confirm_today": self.confirm_today,
            "suggested": self.suggested,
        }


def _fmt(x: float) -> str:
    return f"{x:.1f}"


def _when(prev_on: date, on: date) -> tuple[str, str]:
    gap = (on - prev_on).days
    if 20 <= gap <= 45:
        return "पिछले महीने", "Last month"
    if gap < 20:
        return f"{gap} दिन पहले", f"{gap} days ago"
    return f"पिछली बार ({prev_on.strftime('%d-%m')})", f"Last time ({prev_on.isoformat()})"


def _unit_slip_weight(sex: str, dob: date, r: Reading) -> float | None:
    """Detect a dropped/added decimal point: 72 -> 7.2 or 0.82 -> 8.2."""
    w = r.weight_kg
    if w is None:
        return None
    candidates: list[float] = []
    if w > 30:
        candidates.append(round(w / 10, 1))
    if w < 1.6 and (r.on - dob).days > 60:
        candidates.append(round(w * 10, 1))
    for c in candidates:
        z = zscores(sex, dob, r.on, weight_kg=c)
        if z.waz is not None and -4.5 <= z.waz <= 4:
            return c
    return None


def check(sex: str, dob: date, reading: Reading, history: Sequence[PriorReading], today: date) -> DQResult:
    """Run every data-quality rule on one reading against the child's accepted history."""
    issues: list[Issue] = []
    suggested: dict[str, float] | None = None

    if reading.on > today:
        issues.append(Issue("DQ_FUTURE_DATE", "block"))
    if reading.on < dob:
        issues.append(Issue("DQ_BEFORE_DOB", "block"))
    age_months = (reading.on - dob).days / 30.4375
    if age_months > MAX_AGE_MONTHS:
        issues.append(Issue("DQ_AGE_GT_72", "block", {"age_months": round(age_months, 1)}))

    slip = _unit_slip_weight(sex, dob, reading)
    if slip is not None:
        issues.append(Issue("DQ_UNIT_SLIP", "block", {"value": reading.weight_kg, "suggested": _fmt(slip)}))
        suggested = {"weight_kg": slip}
    if reading.height_cm is not None and reading.height_cm < 3:
        cand = round(reading.height_cm * 100, 1)
        issues.append(Issue("DQ_HEIGHT_UNIT_SLIP", "block", {"value": reading.height_cm, "suggested": cand}))
        suggested = {**(suggested or {}), "height_cm": cand}

    z = zscores(
        sex,
        dob,
        reading.on,
        weight_kg=reading.weight_kg,
        height_cm=reading.height_cm,
        muac_mm=reading.muac_mm,
        oedema=reading.oedema,
    ) if reading.on >= dob else ZScores(None, None, None, None, None, None, {})

    if slip is None:
        if z.flags.get("whz"):
            issues.append(Issue("DQ_WHZ_IMPLAUSIBLE", "block", {"whz": z.whz}))
        if z.flags.get("waz"):
            issues.append(Issue("DQ_WAZ_IMPLAUSIBLE", "block", {"waz": z.waz}))
    if z.flags.get("haz"):
        issues.append(Issue("DQ_HAZ_IMPLAUSIBLE", "block", {"haz": z.haz}))

    prior = sorted((h for h in history if h.on < reading.on), key=lambda h: h.on)
    prev_w = next((h for h in reversed(prior) if h.weight_kg is not None), None)
    if slip is None and reading.weight_kg is not None and prev_w is not None and prev_w.weight_kg:
        gap = (reading.on - prev_w.on).days
        if gap <= CHANGE_WINDOW_DAYS:
            pct = (reading.weight_kg - prev_w.weight_kg) / prev_w.weight_kg
            when_hi, when_en = _when(prev_w.on, reading.on)
            diff = abs(reading.weight_kg - prev_w.weight_kg)
            params = {"prev": _fmt(prev_w.weight_kg), "diff": _fmt(diff), "when": when_hi, "when_en": when_en,
                      "pct": round(pct * 100, 1)}
            # A jump is judged net of the WHO-expected gain for the interval: a young infant
            # normally gains well over 15% in a month.
            prev_waz = zscores(sex, dob, prev_w.on, weight_kg=prev_w.weight_kg).waz if prev_w.on >= dob else None
            expected = expected_weight_gain(sex, (prev_w.on - dob).days, (reading.on - dob).days,
                                            prev_waz if prev_waz is not None else 0.0) or 0.0
            excess = (reading.weight_kg - prev_w.weight_kg - max(expected, 0.0)) / prev_w.weight_kg
            if pct < WEIGHT_DROP_PCT:
                issues.append(Issue("DQ_WEIGHT_DROP", "warn", params))
            elif excess > WEIGHT_JUMP_PCT:
                issues.append(Issue("DQ_WEIGHT_JUMP", "warn", params))
    prev_h = next((h for h in reversed(prior) if h.height_cm is not None), None)
    if reading.height_cm is not None and reading.height_cm >= 3 and prev_h is not None and prev_h.height_cm:
        dec = prev_h.height_cm - reading.height_cm
        if dec > LENGTH_DECREASE_CM:
            issues.append(Issue("DQ_LENGTH_DECREASE", "warn", {"prev": _fmt(prev_h.height_cm), "diff": _fmt(dec)}))

    status: Severity = "ok"
    if any(i.severity == "block" for i in issues):
        status = "block"
    elif any(i.severity == "warn" for i in issues):
        status = "warn"

    # Safety first: evaluate the face-value reading even when it is suspicious. A reading that
    # would mean SAM is never dropped; if it is also suspicious it becomes "confirm today".
    face_status = nutrition_status(z.whz, reading.muac_mm, reading.oedema, z.age_months)
    would_be_sam = face_status == "SAM" and slip is None
    if would_be_sam and status != "ok":
        issues.append(Issue("DQ_CONFIRM_SAM", "info"))
    return DQResult(status=status, issues=issues, z=z, would_be_sam=would_be_sam, suggested=suggested)

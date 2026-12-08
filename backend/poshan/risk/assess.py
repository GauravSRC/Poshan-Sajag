"""One child's tier, 60-day risk and reasons on a given day.

Order (never changed by the model): SAM -> infant under 6 months with a flag -> pending/blocked
reading -> MAM -> forecaster. The forecaster abstains when history is too thin; when its probability
sits inside the uncertainty band around the rising cut-off and the signals pull in opposite
directions, the child is flagged for supervisor review. With AI ranking switched off, only the
rules and the attendance signal decide the tier.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from poshan.features.child_data import ChildData, Measurement
from poshan.features.snapshot import compute
from poshan.risk import explain, rules
from poshan.risk.explain import Reason
from poshan.risk.model import RiskModel

CONFLICT_LOGODDS = 0.25
TIER_ORDER = {t["id"]: t["rank"] for t in rules.rules()["tiers"]}


@dataclass
class Assessment:
    child_id: str
    as_of: date
    tier: str
    status: str | None = None
    safety_codes: list[str] = field(default_factory=list)
    risk: float | None = None
    risk_word: str | None = None
    abstain: str | None = None
    review: bool = False
    attention: list[str] = field(default_factory=list)
    reasons: list[Reason] = field(default_factory=list)
    drivers: dict[str, float] = field(default_factory=dict)
    groups: dict[str, float] = field(default_factory=dict)
    signals: dict[str, Any] = field(default_factory=dict)
    latest: dict[str, Any] | None = None
    model_version: str | None = None
    ai_used: bool = False

    @property
    def tier_meta(self) -> dict[str, Any]:
        return rules.tier_meta(self.tier)

    def to_dict(self, supervisor: bool = False) -> dict[str, Any]:
        t = self.tier_meta
        rw = rules.rules()["risk_words"].get(self.risk_word or "", None)
        d: dict[str, Any] = {
            "child_id": self.child_id, "as_of": self.as_of.isoformat(), "tier": self.tier,
            "tier_hi": t["hi"], "tier_en": t["en"], "color": t["color"], "icon": t["icon"],
            "status": self.status, "safety_codes": self.safety_codes,
            "risk_word": self.risk_word, "risk_word_hi": rw["hi"] if rw else None,
            "abstain": self.abstain, "review": self.review, "attention": self.attention,
            "reasons": [r.to_dict() for r in self.reasons], "signals": self.signals, "latest": self.latest,
            "model_version": self.model_version, "ai_used": self.ai_used,
        }
        if supervisor:
            d["risk"] = None if self.risk is None else round(self.risk, 3)
            d["groups"] = self.groups
            d["drivers"] = self.drivers
        return d


def _latest_dict(m: Measurement | None) -> dict[str, Any] | None:
    if m is None:
        return None
    z = m.z
    return {"date": m.on.isoformat(), "weight_kg": m.weight_kg, "height_cm": m.height_cm, "muac_mm": m.muac_mm,
            "oedema": m.oedema, "whz": None if z is None or z.whz is None else round(z.whz, 2),
            "waz": None if z is None or z.waz is None else round(z.waz, 2),
            "haz": None if z is None or z.haz is None else round(z.haz, 2), "dq": m.status}


def assess(cd: ChildData, as_of: date, model: RiskModel | None, use_model: bool = True) -> Assessment:
    age = cd.age_months(as_of)
    up_to = [m for m in cd.measurements if m.on <= as_of]
    newest = up_to[-1] if up_to else None
    latest = cd.latest_valid(as_of)
    dq_pending = newest is not None and newest is not latest and (newest.status == "block" or newest.pending) \
        and (newest.superseded_on is None or newest.superseded_on > as_of)

    if latest is not None and latest.z is not None:
        z = latest.z
        safety = rules.classify(z.age_months if z.age_months is not None else cd.age_months(latest.on),
                                z.whz, z.waz, latest.muac_mm, latest.oedema)
    else:
        safety = rules.SafetyResult(None)

    a = Assessment(cd.child_id, as_of, "ok", status=safety.status, safety_codes=list(safety.codes),
                   latest=_latest_dict(latest))
    absent = cd.absent_streak(as_of) if cd.hcm_dates else 0
    if rules.attendance_signal(age, absent):
        a.attention.append("attendance")
    a.signals = {"age_months": round(age, 1), "absent_streak": absent, "dq_pending": dq_pending,
                 "newest_reading": _latest_dict(newest) if dq_pending else None}

    def rule_reasons() -> list[Reason]:
        z = latest.z if latest is not None else None
        return [explain.rule_reason(c, whz=z.whz if z else None, waz=z.waz if z else None,
                                    muac=latest.muac_mm if latest else None, sex=cd.sex) for c in safety.codes]

    if safety.tier in ("sam", "u6"):
        a.tier = safety.tier or "ok"
        a.reasons = rule_reasons()
        return a
    if dq_pending:
        a.tier, a.abstain = "check", "dq_pending"
        a.reasons = [explain.rule_reason("DQ_PENDING")]
        return a
    if safety.tier == "mam":
        a.tier = "mam"
        a.reasons = rule_reasons()
        return a

    attention_reasons = [explain.rule_reason("ATTENDANCE", n=absent, sex=cd.sex)] if a.attention else []
    in_scope = 6 <= age < 60
    snap = compute(cd, as_of) if in_scope else None
    if snap is not None:
        a.signals.update({k: snap.context.get(k) for k in ("months_flat", "flat_weight", "thr_missed_recent",
                                                            "thr_missed_3", "illness_type", "illness_days",
                                                            "attendance_pct", "whz_from", "whz_to")})
        a.signals["illness_since_measure"] = bool(snap.features.get("illness_since_measure") == 1.0)
    if not in_scope or not use_model or model is None:
        a.tier = "watch" if a.attention else "ok"
        a.reasons = attention_reasons
        return a
    assert snap is not None
    if not snap.eligible:
        a.tier, a.abstain = "check", snap.reason
        a.reasons = [explain.rule_reason("ABSTAIN"), *attention_reasons]
        return a

    s = model.score(snap.features)
    th = model.thresholds
    a.ai_used, a.model_version = True, model.version
    a.risk, a.risk_word = s.p, model.band(s.p)
    a.groups = explain.grouped(s.contrib)
    a.drivers = explain.driver_scores(s.contrib)
    tier = {"high": "rising", "medium": "watch", "low": "ok"}[a.risk_word]
    if a.attention and TIER_ORDER[tier] > TIER_ORDER["watch"]:
        tier = "watch"
    a.tier = tier
    pos = max(a.groups.values(), default=0.0)
    neg = min(a.groups.values(), default=0.0)
    a.review = abs(s.p - th["rising"]) <= th["uncertainty_band"] and pos >= CONFLICT_LOGODDS \
        and neg <= -CONFLICT_LOGODDS
    sources = set(cd.sources) if cd.sources else None
    reasons = explain.model_reasons(s.contrib, snap.features, snap.context, cd.sex, sources) \
        if tier in ("rising", "watch") else []
    if attention_reasons and not any(r.group == "attendance" for r in reasons):
        reasons = [*attention_reasons, *reasons][: explain.MAX_REASONS]
    a.reasons = reasons
    return a

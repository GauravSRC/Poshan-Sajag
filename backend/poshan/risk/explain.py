"""Layer 3: reasons in plain Hindi from per-feature contributions (no generative text).

Contributions from `pred_contrib` are summed into groups. Anthropometric features are one group
("growth"): they are strongly correlated, so per-feature attributions split credit among them
arbitrarily, and the worker sees one growth reason phrased from the observed pattern (flat weight,
then falling WHZ, then low WHZ). Age and data-recency are model inputs but are context, not reasons:
the worker cannot act on them; supervisors see the full grouped table. A group is shown only when its
contribution is positive and its template can be filled truthfully from the child's own record.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

PHRASEBOOK = Path(__file__).with_name("phrasebook_hi.yaml")

GROUPS: dict[str, list[str]] = {
    "growth": ["whz", "waz", "haz", "muacz", "muac_mm", "whz_slope_60", "whz_slope_120", "wt_velocity_ratio", "months_flat"],
    "thr": ["thr_missed_3", "thr_missed_consecutive"],
    "illness": ["days_since_illness", "illness_since_measure"],
    "attendance": ["hcm_attendance_4w"],
    "sibling": ["sibling_sam"],
    "lbw": ["lbw"],
    "household": ["hh_size", "migration"],
    "vaccines": ["vaccines_overdue"],
    "season": ["monsoon", "month_sin", "month_cos"],
    "age": ["age_months"],
    "data": ["dq_issues_120d", "days_since_measure"],
}
CONTEXT_GROUPS = {"age", "data"}

# Drivers behind the rising-risk actions (R-RISE-*): the action whose driver contributes most wins.
# The current WHZ level is the status itself, not a driver, so it is not part of any.
DRIVERS: dict[str, list[str]] = {
    "thr": ["thr_missed_3", "thr_missed_consecutive"],
    "illness": ["days_since_illness", "illness_since_measure"],
    "flat": ["months_flat", "wt_velocity_ratio", "whz_slope_60", "whz_slope_120"],
    "attendance": ["hcm_attendance_4w"],
}

SOURCES: dict[str, list[str]] = {
    "growth": ["pt"], "thr": ["pt", "frs"], "attendance": ["pt"], "illness": ["ekavach"],
    "sibling": ["family_id", "ekavach"], "lbw": ["ekavach"], "household": ["family_id"], "vaccines": ["uwin"],
    "season": [], "age": [], "rule": ["pt"],
}

MIN_CONTRIB = 0.02     # log-odds; smaller contributions are noise, not reasons
MAX_REASONS = 3


@dataclass
class Reason:
    code: str
    group: str
    hi: str
    en: str
    sources: list[str] = field(default_factory=list)
    weight: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@cache
def phrasebook() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(PHRASEBOOK.read_text(encoding="utf-8"))
    return data


def fmt_z(v: float) -> str:
    s = f"{v:.1f}"
    return s.replace("-", "−") if s != "-0.0" else "0.0"


def _fill(section: str, code: str, **vals: Any) -> tuple[str, str]:
    t = phrasebook()[section][code]
    return t["hi"].format(**vals), t["en"].format(**vals)


def source_labels(group: str, available: set[str] | None = None) -> list[str]:
    labels = phrasebook()["sources"]
    codes = SOURCES.get(group, [])
    if available is not None:
        codes = [c for c in codes if c in available] or codes[:1]
    return [labels[c] for c in codes]


def grouped(contrib: dict[str, float], groups: dict[str, list[str]] = GROUPS) -> dict[str, float]:
    return {g: round(sum(contrib.get(f, 0.0) for f in fs), 4) for g, fs in groups.items()}


def oblique(phrase: str) -> str:
    """Hindi oblique case before a postposition: "बड़ा भाई" + "का" -> "बड़े भाई का"."""
    words = phrase.split()
    if words and words[0].endswith("ा") and len(words) > 1:
        words[0] = words[0][:-1] + "े"
    return " ".join(words)


def came(sex: str) -> str:
    return "आई" if sex == "F" else "आया"


def _model_phrase(group: str, f: dict[str, float], ctx: dict[str, Any], sex: str) -> tuple[str, str, str] | None:
    """(code, hi, en) for one group, or None when the record does not support a truthful sentence."""
    if group == "growth":
        # most specific true pattern first: a long plateau, then a fall in WHZ, then a short plateau
        months = int(round(float(ctx.get("months_flat") or 0)))
        flat = months >= 2 and ctx.get("flat_weight") is not None
        wf, wt = ctx.get("whz_from"), ctx.get("whz_to")
        falling = wf is not None and wt is not None and wf - wt >= 0.4
        if flat and (months >= 3 or not falling):
            return ("growth.flat", *_fill("model", "growth.flat", months=months, kg=f"{ctx['flat_weight']:.1f}"))
        if falling and wf is not None and wt is not None:
            return ("growth.falling", *_fill("model", "growth.falling", whz_from=fmt_z(wf), whz_to=fmt_z(wt)))
        muac = f.get("muac_mm")
        if muac is not None and muac == muac and muac < 130:
            return ("growth.muac", *_fill("model", "growth.muac", muac=int(muac)))
        whz = f.get("whz")
        if whz is not None and whz == whz and whz < -1.0:
            code = "growth.near" if whz < -1.5 else "growth.low"
            return (code, *_fill("model", code, whz_to=fmt_z(whz)))
        return None
    if group == "thr":
        n = int(f.get("thr_missed_consecutive") or 0)
        if n == 1:
            return ("thr.consecutive_1", *_fill("model", "thr.consecutive_1"))
        if n >= 2:
            return ("thr.consecutive", *_fill("model", "thr.consecutive", n=n))
        m = int(f.get("thr_missed_3") or 0)
        return ("thr.some", *_fill("model", "thr.some", n=m)) if m >= 1 else None
    if group == "illness":
        days = ctx.get("illness_days")
        kind = ctx.get("illness_type")
        if days is None or kind is None or days > 45:
            return None
        names = phrasebook()["illness_names"].get(kind, {"hi": kind, "en": kind})
        code = "illness.since_measure" if f.get("illness_since_measure") == 1.0 else "illness.recent"
        return (code, *_fill("model", code, days=days, illness_hi=names["hi"], illness_en=names["en"]))
    if group == "attendance":
        streak = int(ctx.get("absent_streak") or 0)
        if streak >= 3:
            return ("attendance.streak", *_fill("model", "attendance.streak", n=streak, came_hi=came(sex)))
        pct = ctx.get("attendance_pct")
        if pct is not None and pct < 80:
            return ("attendance.low", *_fill("model", "attendance.low", pct=pct))
        return None
    if group == "sibling":
        if f.get("sibling_sam") != 1.0:
            return None
        if ctx.get("sibling_relation_hi") and ctx.get("sibling_sam_year"):
            return ("sibling.known", *_fill("model", "sibling.known", relation_hi=oblique(ctx["sibling_relation_hi"]),
                                            relation_en=str(ctx.get("sibling_relation_en") or "Sibling").capitalize(),
                                            year=ctx["sibling_sam_year"]))
        return ("sibling.unknown", *_fill("model", "sibling.unknown"))
    if group == "lbw":
        bw = ctx.get("birth_weight")
        return ("lbw", *_fill("model", "lbw", bw=f"{bw:.1f}")) if f.get("lbw") == 1.0 and bw else None
    if group == "household":
        if f.get("migration") == 1.0:
            return ("household.migration", *_fill("model", "household.migration"))
        size = f.get("hh_size")
        if size is not None and size == size and size >= 7:
            return ("household.size", *_fill("model", "household.size", n=int(size)))
        return None
    if group == "vaccines":
        n = int(f.get("vaccines_overdue") or 0)
        if n == 1:
            return ("vaccines_1", *_fill("model", "vaccines_1"))
        return ("vaccines", *_fill("model", "vaccines", n=n)) if n >= 2 else None
    if group == "season":
        return ("season", *_fill("model", "season")) if f.get("monsoon") == 1.0 else None
    if group == "age":
        months = int(f.get("age_months") or 0)
        return ("age.young", *_fill("model", "age.young", months=months)) if 6 <= months < 24 else None
    return None


def model_reasons(contrib: dict[str, float], features: dict[str, float], ctx: dict[str, Any], sex: str,
                  available_sources: set[str] | None = None, k: int = MAX_REASONS) -> list[Reason]:
    out: list[Reason] = []
    for group, w in sorted(grouped(contrib).items(), key=lambda t: -t[1]):
        if group in CONTEXT_GROUPS or w < MIN_CONTRIB:
            continue
        ph = _model_phrase(group, features, ctx, sex)
        if ph is None:
            continue
        code, hi, en = ph
        out.append(Reason(code, group, hi, en, source_labels(group, available_sources), round(w, 4)))
        if len(out) == k:
            break
    if not out:
        # nothing the worker can act on: say plainly that age is what raises the estimate
        w = grouped(contrib).get("age", 0.0)
        ph = _model_phrase("age", features, ctx, sex) if w >= MIN_CONTRIB else None
        if ph is not None:
            out.append(Reason(ph[0], "age", ph[1], ph[2], [], round(w, 4)))
    return out


def rule_reason(code: str, whz: float | None = None, waz: float | None = None, muac: float | None = None,
                n: int | None = None, sex: str = "F") -> Reason:
    vals: dict[str, Any] = {
        "whz": fmt_z(whz) if whz is not None else "—",
        "waz": fmt_z(waz) if waz is not None else "—",
        "muac": int(round(muac)) if muac is not None else "—",
        "n": n if n is not None else 0,
        "came_hi": came(sex),
    }
    hi, en = _fill("rules", code, **vals)
    group = "attendance" if code == "ATTENDANCE" else "rule"
    return Reason(code, group, hi, en, source_labels(group))


def driver_scores(contrib: dict[str, float]) -> dict[str, float]:
    return grouped(contrib, DRIVERS)

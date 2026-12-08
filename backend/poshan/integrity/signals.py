"""Data-integrity signals per centre: simple, explainable rules and statistics over the records.

A signal is a reason for a supervisor to look, never an accusation, and nothing here changes a record or
triggers a penalty. Thresholds are listed in docs/INTEGRITY.md. Evidence refers to records by pseudonymous ID.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

WINDOW_DAYS = 200
HEAPING_EXPECTED = 0.2          # two of the ten possible last digits
HEAPING_REVIEW, HEAPING_HIGH = 0.35, 0.45
MIN_WEIGHTS = 30
IDENTICAL_SHARE = 0.25
BURST_ENTRIES, BURST_SECONDS = 10, 300
BACKDATED_DAYS, BACKDATED_SHARE = 7, 0.3
ODD_HOURS = (6, 21)
ODD_HOURS_SHARE = 0.3
MIN_ENTRIES = 10
OVERRIDE_SHARE = 0.5
UNVERIFIED_SHARE = 0.2
UNMEASURED_DAYS, UNMEASURED_SHARE = 35, 0.3
REFERRAL_DAYS = 7


@dataclass(frozen=True)
class Reading:
    mid: str
    child_id: str
    on: date
    weight_kg: float | None
    muac_mm: float | None
    status: str
    confirmed: bool
    corrects: str | None
    whz: float | None
    created_at: datetime | None


@dataclass(frozen=True)
class Ration:
    month: str
    received: int
    issued: int
    face_verified: int


@dataclass
class CentreData:
    awc: str
    child_ids: list[str]
    readings: list[Reading]
    rations: list[Ration] = field(default_factory=list)
    referrals_waiting: list[tuple[str, datetime]] = field(default_factory=list)  # (child id, sent at)


@dataclass
class Flag:
    awc: str
    code: str
    severity: str                  # high | review
    value: float
    threshold: float
    title_hi: str
    title_en: str
    detail_hi: str
    detail_en: str
    evidence: list[dict[str, Any]] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.awc}:{self.code}"

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "key": self.key}


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def heaping(c: CentreData, recent: list[Reading]) -> Flag | None:
    weights = [r.weight_kg for r in recent if r.weight_kg is not None]
    if len(weights) < MIN_WEIGHTS:
        return None
    share = sum(round(w * 10) % 5 == 0 for w in weights) / len(weights)
    if share < HEAPING_REVIEW:
        return None
    digits: dict[int, int] = defaultdict(int)
    for w in weights:
        digits[round(w * 10) % 10] += 1
    return Flag(c.awc, "HEAPING", "high" if share >= HEAPING_HIGH else "review", round(share, 3), HEAPING_REVIEW,
                "वज़न का .0/.5 पर गोल होना", "Weights rounded to .0 or .5",
                f"{len(weights)} में से {_pct(share)} वज़न .0 या .5 पर हैं; सामान्यतः लगभग 20% होते हैं। तराज़ू और पढ़ने का तरीका देखें।",
                f"{_pct(share)} of {len(weights)} weights end in .0 or .5; about 20% is expected. Check the scale and reading practice.",
                [{"last_digit": d, "count": digits.get(d, 0)} for d in range(10)])


def identical(c: CentreData, recent: list[Reading]) -> Flag | None:
    by_child: dict[str, list[Reading]] = defaultdict(list)
    for r in recent:
        if r.weight_kg is not None:
            by_child[r.child_id].append(r)
    pairs, same, examples = 0, 0, []
    for cid, rows in by_child.items():
        rows.sort(key=lambda r: r.on)
        for a, b in zip(rows, rows[1:], strict=False):
            pairs += 1
            if a.weight_kg == b.weight_kg:
                same += 1
                examples.append({"child_id": cid, "weight_kg": b.weight_kg, "dates": [str(a.on), str(b.on)]})
    if pairs < MIN_WEIGHTS or same / pairs < IDENTICAL_SHARE:
        return None
    share = same / pairs
    return Flag(c.awc, "IDENTICAL", "review", round(share, 3), IDENTICAL_SHARE,
                "लगातार एक-सा वज़न", "Same weight repeated",
                f"{_pct(share)} बार बच्चे का वज़न पिछले माप जैसा ही दर्ज हुआ।",
                f"{_pct(share)} of consecutive readings repeat the previous weight exactly.", examples[:10])


def entry_times(c: CentreData, recent: list[Reading]) -> list[Flag]:
    """Bulk, late-dated and out-of-hours entry. Only readings with a device entry time are judged."""
    timed = sorted((r for r in recent if r.created_at is not None), key=lambda r: r.created_at or datetime.min)
    if len(timed) < MIN_ENTRIES:
        return []
    out: list[Flag] = []
    best, start = (0, 0), 0
    for end, r in enumerate(timed):
        assert r.created_at is not None
        while (r.created_at - (timed[start].created_at or r.created_at)).total_seconds() > BURST_SECONDS:
            start += 1
        if end - start + 1 > best[0]:
            best = (end - start + 1, start)
    if best[0] >= BURST_ENTRIES:
        rows = timed[best[1]:best[1] + best[0]]
        out.append(Flag(c.awc, "BURST", "high", best[0], BURST_ENTRIES,
                        "कुछ ही मिनटों में बहुत सारी प्रविष्टियाँ", "Many entries within minutes",
                        f"{BURST_SECONDS // 60} मिनट के भीतर {best[0]} माप दर्ज हुए।",
                        f"{best[0]} readings were entered within {BURST_SECONDS // 60} minutes.",
                        [{"child_id": r.child_id, "measured_on": str(r.on), "entered_at": str(r.created_at)}
                         for r in rows[:10]]))
    late = [r for r in timed if r.created_at and (r.created_at.date() - r.on).days > BACKDATED_DAYS]
    if len(late) / len(timed) >= BACKDATED_SHARE:
        share = len(late) / len(timed)
        out.append(Flag(c.awc, "BACKDATED", "high", round(share, 3), BACKDATED_SHARE,
                        "पुरानी तारीख़ की प्रविष्टियाँ", "Back-dated entries",
                        f"{_pct(share)} माप, तारीख़ के {BACKDATED_DAYS} दिन से ज़्यादा बाद दर्ज हुए।",
                        f"{_pct(share)} of readings were entered more than {BACKDATED_DAYS} days after their date.",
                        [{"child_id": r.child_id, "measured_on": str(r.on), "entered_at": str(r.created_at)}
                         for r in late[:10]]))
    odd = [r for r in timed if r.created_at and not ODD_HOURS[0] <= r.created_at.hour < ODD_HOURS[1]]
    if len(odd) / len(timed) >= ODD_HOURS_SHARE:
        share = len(odd) / len(timed)
        out.append(Flag(c.awc, "ODD_HOURS", "review", round(share, 3), ODD_HOURS_SHARE,
                        "देर रात या तड़के प्रविष्टियाँ", "Entries late at night or very early",
                        f"{_pct(share)} प्रविष्टियाँ सुबह 6 से पहले या रात 9 के बाद हुईं।",
                        f"{_pct(share)} of entries were made before 06:00 or after 21:00.",
                        [{"child_id": r.child_id, "entered_at": str(r.created_at)} for r in odd[:10]]))
    return out


def overrides(c: CentreData, recent: list[Reading]) -> Flag | None:
    warned = [r for r in recent if r.status == "warn" and r.created_at is not None]
    if len(warned) < MIN_ENTRIES:
        return None
    share = sum(r.confirmed for r in warned) / len(warned)
    if share < OVERRIDE_SHARE:
        return None
    return Flag(c.awc, "DQ_OVERRIDE", "review", round(share, 3), OVERRIDE_SHARE,
                "जाँच की चेतावनी बार-बार हटाना", "Quality warnings often overridden",
                f"{len(warned)} चेतावनियों में से {_pct(share)} को बिना दोबारा तौले पक्का किया गया।",
                f"{_pct(share)} of {len(warned)} warned readings were confirmed without re-weighing.",
                [{"child_id": r.child_id, "measured_on": str(r.on)} for r in warned[:10]])


def _severe(r: Reading) -> bool:
    return (r.whz is not None and r.whz < -3) or (r.muac_mm is not None and r.muac_mm < 115)


def sam_cleared(c: CentreData, recent: list[Reading]) -> Flag | None:
    """A correction on the same date that moves a child out of severe wasting: no new measurement behind it."""
    by_id = {r.mid: r for r in c.readings}
    cases = []
    for r in recent:
        old = by_id.get(r.corrects) if r.corrects else None
        if old is not None and old.on == r.on and _severe(old) and not _severe(r):
            cases.append({"child_id": r.child_id, "date": str(r.on), "was_kg": old.weight_kg, "now_kg": r.weight_kg})
    if not cases:
        return None
    return Flag(c.awc, "SAM_CLEARED", "high", len(cases), 1, "सुधार से गंभीर श्रेणी हटना",
                "Severe status removed by a correction",
                f"{len(cases)} बच्चे का माप सुधारने पर गंभीर श्रेणी हट गई, बिना नए माप के। घर जाकर दोबारा नापें।",
                f"{len(cases)} correction(s) removed severe status without a new measurement. Re-measure in person.",
                cases[:10])


def rations(c: CentreData) -> Flag | None:
    bad = [r for r in c.rations
           if r.issued > r.received or (r.issued and (r.issued - r.face_verified) / r.issued > UNVERIFIED_SHARE)]
    if not bad:
        return None
    worst = max((r.issued - r.face_verified) / r.issued for r in bad if r.issued)
    return Flag(c.awc, "RATION", "high", round(worst, 3), UNVERIFIED_SHARE,
                "राशन (THR) का हिसाब मेल नहीं खाता", "Take-home ration records do not match",
                "बाँटा गया राशन, प्राप्त स्टॉक या चेहरा-सत्यापन से मेल नहीं खाता। स्टॉक रजिस्टर देखें।",
                "Packets issued do not match stock received or face verification. Check the stock register.",
                [{"month": r.month, "received": r.received, "issued": r.issued, "face_verified": r.face_verified}
                 for r in c.rations])


def unmeasured(c: CentreData, today: date) -> Flag | None:
    seen = {r.child_id for r in c.readings if (today - r.on).days <= UNMEASURED_DAYS}
    if not c.child_ids:
        return None
    missing = [cid for cid in c.child_ids if cid not in seen]
    share = len(missing) / len(c.child_ids)
    if share < UNMEASURED_SHARE:
        return None
    return Flag(c.awc, "UNMEASURED", "review", round(share, 3), UNMEASURED_SHARE,
                "मासिक माप बाकी", "Monthly measurements missing",
                f"{_pct(share)} बच्चों का पिछले {UNMEASURED_DAYS} दिन में माप दर्ज नहीं है।",
                f"{_pct(share)} of children have no reading in the last {UNMEASURED_DAYS} days.",
                [{"child_id": cid} for cid in missing[:10]])


def referrals(c: CentreData, now: datetime) -> Flag | None:
    old = [(cid, at) for cid, at in c.referrals_waiting if now - at > timedelta(days=REFERRAL_DAYS)]
    if not old:
        return None
    return Flag(c.awc, "REFERRAL_OPEN", "review", len(old), 1, "रेफ़रल की पुष्टि बाकी", "Referrals not confirmed",
                f"{len(old)} रेफ़रल {REFERRAL_DAYS} दिन बाद भी ANM/NRC से पुष्ट नहीं हुए।",
                f"{len(old)} referral(s) still unconfirmed after {REFERRAL_DAYS} days.",
                [{"child_id": cid, "sent": str(at.date())} for cid, at in old[:10]])


def centre_flags(c: CentreData, now: datetime) -> list[Flag]:
    today = now.date()
    recent = [r for r in c.readings if (today - r.on).days <= WINDOW_DAYS]
    found = [heaping(c, recent), identical(c, recent), overrides(c, recent), sam_cleared(c, recent), rations(c),
             unmeasured(c, today), referrals(c, now), *entry_times(c, recent)]
    return sorted((f for f in found if f), key=lambda f: (f.severity != "high", f.code))


def peer_percentiles(centres: Sequence[CentreData], now: datetime) -> dict[str, dict[str, float]]:
    """Where each centre sits among its peers on rounding and coverage (context, not a ranking)."""
    today = now.date()
    rounding, coverage = {}, {}
    for c in centres:
        w = [r.weight_kg for r in c.readings if r.weight_kg is not None and (today - r.on).days <= WINDOW_DAYS]
        rounding[c.awc] = sum(round(x * 10) % 5 == 0 for x in w) / len(w) if w else 0.0
        seen = {r.child_id for r in c.readings if (today - r.on).days <= UNMEASURED_DAYS}
        coverage[c.awc] = len(seen) / len(c.child_ids) if c.child_ids else 0.0
    out: dict[str, dict[str, float]] = {}
    for c in centres:
        out[c.awc] = {}
        for name, values in (("rounding", rounding), ("coverage", coverage)):
            below = sum(v < values[c.awc] for v in values.values())
            out[c.awc][f"{name}_share"] = round(values[c.awc], 3)
            out[c.awc][f"{name}_percentile"] = round(100 * below / max(1, len(values) - 1))
            out[c.awc][f"{name}_peer_median"] = round(median(values.values()), 3)
    return out

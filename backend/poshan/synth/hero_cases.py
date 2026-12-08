"""Deterministic demo children (all fictional), injected into the synthetic block.

AWC-07 (worker Sunita) holds the five scripted cases; AWC-15 holds a SAM referral that has been
pending for 52 hours so the supervisor sees an escalation. Trajectories are given as target WHZ
values per growth-monitoring visit (weights are derived with the WHO LMS inverse) unless the
script fixes the exact weight (Aarav flat at 8.0 kg, Kabir 8.4 kg last month).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

HERO_AWC = 7
ESCALATION_AWC = 15


@dataclass
class Hero:
    key: str
    awc: int
    given: tuple[str, str]
    sex: str
    dob: date
    mother: tuple[str, str]
    father: tuple[str, str]
    surname: tuple[str, str]
    haz: float
    # month index (0 = first visit in the record window) -> target WHZ or exact weight
    whz_by_visit: dict[str, float] = field(default_factory=dict)
    weight_by_visit: dict[str, float] = field(default_factory=dict)
    extra_visits: dict[str, float] = field(default_factory=dict)  # ISO date -> target WHZ (home visits)
    muac_by_visit: dict[str, int] = field(default_factory=dict)
    household: dict[str, Any] = field(default_factory=dict)
    thr_missed_cycles: list[str] = field(default_factory=list)   # "YYYY-MM"
    illness: list[tuple[str, str, bool]] = field(default_factory=list)  # (onset ISO, type, reported)
    hcm_absent_from: str | None = None
    skip_visits_after: str | None = None   # no GM visit on/after this date (measured during the demo)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)


def heroes(demo_today: date) -> list[Hero]:
    t = demo_today
    iso = date.isoformat
    return [
        Hero(
            key="priya", awc=HERO_AWC, given=("Priya", "प्रिया"), sex="F", dob=date(2024, 12, 2),
            mother=("Kanchan", "कंचन"), father=("Raju", "राजू"), surname=("Nishad", "निषाद"), haz=-1.9,
            whz_by_visit={
                "2025-11": -1.0, "2025-12": -1.1, "2026-01": -1.0, "2026-02": -1.2, "2026-03": -1.3,
                "2026-04": -1.3, "2026-05": -1.5, "2026-06": -1.6, "2026-07": -1.9, "2026-08": -1.9,
                "2026-09": -1.8, "2026-10": -1.9, "2026-11": -2.3, "2026-12": -3.25,
            },
            muac_by_visit={"2026-12": 112},
            household={"food_insecure": True, "migration": False, "sibling_sam": False, "size": 6,
                       "social_group": "C"},
            illness=[(iso(t - timedelta(days=21)), "diarrhoea", True)],
            events=[{"type": "appetite_test", "date": iso(t), "result": "failed", "by": "AWW"}],
        ),
        Hero(
            key="aarav", awc=HERO_AWC, given=("Aarav", "आरव"), sex="M", dob=date(2025, 11, 5),
            mother=("Geeta", "गीता"), father=("Mahesh", "महेश"), surname=("Yadav", "यादव"), haz=-1.2,
            weight_by_visit={
                "2025-12": 4.0, "2026-01": 5.0, "2026-02": 5.8, "2026-03": 6.4, "2026-04": 6.9,
                "2026-05": 7.3, "2026-06": 7.6, "2026-07": 7.8, "2026-08": 8.0, "2026-09": 8.0,
                "2026-10": 8.0, "2026-11": 8.0,
            },
            skip_visits_after=iso(t),
            household={"food_insecure": True, "migration": False, "sibling_sam": True, "sibling_sam_year": 2024,
                       "sibling_relation_hi": "बड़ी बहन", "sibling_relation_en": "elder sister",
                       "sibling_name": ("Khushi", "खुशी"), "size": 5, "social_group": "B"},
            thr_missed_cycles=["2026-11", "2026-12"],
            events=[{"type": "sibling_sam_treatment", "date": "2024-08-14", "detail": "NRC admission (elder sister)",
                     "source": "ekavach"}],
        ),
        Hero(
            key="sana", awc=HERO_AWC, given=("Sana", "सना"), sex="F", dob=date(2026, 1, 5),
            mother=("Shabana", "शबाना"), father=("Salim", "सलीम"), surname=("Ansari", "अंसारी"), haz=-0.8,
            whz_by_visit={
                "2026-02": -0.2, "2026-03": -0.3, "2026-04": -0.3, "2026-05": -0.4, "2026-06": -0.4,
                "2026-07": -0.5, "2026-08": -0.5, "2026-09": -0.6, "2026-10": -0.65, "2026-11": -0.75,
            },
            extra_visits={iso(t - timedelta(days=5)): -1.8},
            skip_visits_after=iso(t),
            household={"food_insecure": False, "migration": False, "sibling_sam": False, "size": 4,
                       "social_group": "A"},
            illness=[(iso(t - timedelta(days=9)), "diarrhoea", True)],
            sources={"uwin": {"given_latin": "Baby of Shabana", "phone": None}},
        ),
        Hero(
            key="ananya", awc=HERO_AWC, given=("Ananya", "अनन्या"), sex="F", dob=date(2022, 11, 20),
            mother=("Savita", "सविता"), father=("Sunil", "सुनील"), surname=("Maurya", "मौर्य"), haz=-1.1,
            whz_by_visit={m: -0.55 for m in (
                "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06",
                "2026-07", "2026-08", "2026-09", "2026-10", "2026-11")},
            skip_visits_after=iso(t),
            household={"food_insecure": False, "migration": False, "sibling_sam": False, "size": 5,
                       "social_group": "A"},
            hcm_absent_from=iso(t - timedelta(days=10)),
        ),
        Hero(
            key="kabir", awc=HERO_AWC, given=("Kabir", "कबीर"), sex="M", dob=date(2026, 3, 1),
            mother=("Poonam", "पूनम"), father=("Ajay", "अजय"), surname=("Pal", "पाल"), haz=-0.3,
            weight_by_visit={
                "2026-04": 4.6, "2026-05": 5.6, "2026-06": 6.4, "2026-07": 7.0, "2026-08": 7.5,
                "2026-09": 7.8, "2026-10": 8.1, "2026-11": 8.4,
            },
            skip_visits_after=iso(t),
            household={"food_insecure": False, "migration": False, "sibling_sam": False, "size": 4,
                       "social_group": "B"},
        ),
        Hero(
            key="deepak", awc=ESCALATION_AWC, given=("Deepak", "दीपक"), sex="M", dob=date(2025, 6, 10),
            mother=("Mamta", "ममता"), father=("Pappu", "पप्पू"), surname=("Bind", "बिंद"), haz=-2.2,
            whz_by_visit={
                "2025-11": -1.4, "2025-12": -1.5, "2026-01": -1.6, "2026-02": -1.6, "2026-03": -1.7,
                "2026-04": -1.8, "2026-05": -1.9, "2026-06": -2.0, "2026-07": -2.3, "2026-08": -2.5,
                "2026-09": -2.4, "2026-10": -2.6, "2026-11": -2.8,
            },
            extra_visits={iso(t - timedelta(days=3)): -3.4},
            skip_visits_after=iso(t - timedelta(days=4)),
            household={"food_insecure": True, "migration": True, "sibling_sam": False, "size": 7,
                       "social_group": "C"},
            events=[{"type": "appetite_test", "date": iso(t - timedelta(days=3)), "result": "failed", "by": "ANM"}],
        ),
    ]

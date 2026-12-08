"""Daily list ("आज की सूची") for one centre, capped at the centre's capacity k (default 5).

Order: priority class (SAM / under-6 safety, then blocking data quality, then overdue, then MAM, then
rising, then attendance watch, then due follow-ups), then calibrated risk x urgency (days overdue, days
since the last measurement). With AI ranking switched off, AI-driven actions are left out and only
the rules, data-quality checks and overdue follow-ups decide the list; a banner says so.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from poshan.actions import engine
from poshan.core.models import Action
from poshan.risk.assess import Assessment

CLASS_ORDER = ["safety", "dq", "overdue", "mam", "rising", "watch", "followup"]
CLASS_BASE = {"safety": 1.0, "dq": 0.9, "overdue": 0.3, "mam": 0.5, "rising": 0.2, "watch": 0.1, "followup": 0.1}
LOOKAHEAD_DAYS = 7
OVERDUE_CAP_DAYS = 14
KILL_SWITCH_BANNER = {
    "hi": "AI जोखिम क्रम बंद है: सूची केवल सुरक्षा नियम, माप-जाँच और बकाया काम से बनी है।",
    "en": "AI risk ranking is off: the list uses safety rules, data checks and overdue follow-ups only.",
}


@dataclass
class Item:
    action: Action
    cls: str
    score: float
    overdue_days: int
    extra: dict[str, Any] = field(default_factory=dict)


def classify(act: Action, a: Assessment | None, today: date) -> str:
    cls = engine.class_of(act.rule_id)
    if cls == "safety":
        return cls
    if cls == "dq":
        # only a blocked / same-day reading jumps the queue; an older warned one is re-measured at the next visit
        return "dq" if (act.params or {}).get("urgent", True) else ("overdue" if act.due < today else "followup")
    if act.due < today:
        return "overdue"
    if cls == "rising" and act.rule_id == "R-RISE-ATT" and (a is None or a.tier != "rising"):
        return "watch"
    return cls


def days_since_measure(a: Assessment | None, today: date) -> int:
    if a is None or not a.latest:
        return 90
    return (today - date.fromisoformat(a.latest["date"])).days


def rank(actions: list[Action], assessments: dict[str, Assessment], today: date, ai_on: bool) -> list[Item]:
    items: list[Item] = []
    for act in actions:
        if act.status != "pending":
            continue
        if not ai_on and act.ai_driven:
            continue
        a = assessments.get(act.child_id)
        cls = classify(act, a, today)
        if cls not in ("safety", "dq", "overdue") and (act.due - today).days > LOOKAHEAD_DAYS:
            continue
        if not ai_on and cls in ("rising", "watch"):
            continue
        overdue = max(0, (today - act.due).days)
        risk = a.risk if (a is not None and ai_on and a.risk is not None) else None
        base = risk if risk is not None else CLASS_BASE[cls]
        urgency = 1.0 + 0.5 * min(overdue, OVERDUE_CAP_DAYS) / OVERDUE_CAP_DAYS \
            + min(days_since_measure(a, today), 90) / 360
        items.append(Item(act, cls, base * urgency, overdue))
    items.sort(key=lambda it: (CLASS_ORDER.index(it.cls), -it.score, it.action.child_id))
    return items


def plan(actions: list[Action], assessments: dict[str, Assessment], today: date, ai_on: bool, k: int) \
        -> tuple[list[Item], list[Item]]:
    """(today's list, the rest still pending) for one centre."""
    ranked = rank(actions, assessments, today, ai_on)
    return ranked[:k], ranked[k:]

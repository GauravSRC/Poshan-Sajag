"""Decision table -> exactly one active action per child.

`resolve()` is pure: given a child's record and today's assessment it returns the winning rule, the
other applicable rules (queued as "next") and a trigger key. `reconcile()` applies the decision to
the database: it never re-creates an action whose trigger was already handled, supersedes a lower
priority action, and closes an action whose condition no longer holds. Every change is audited.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.core.audit import audit
from poshan.core.models import Action, Handoff
from poshan.features.child_data import ChildData
from poshan.risk.assess import Assessment

ILLNESS_DAYS = 14
FLAT_MONTHS = 2.0
APPETITE_TEST_DAYS = 7
SAFETY_TIERS = ("sam", "u6")
DQ_NEXT_VISIT_DAYS = 7


@lru_cache(maxsize=1)
def table() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(Path(__file__).with_name("decision_table.yaml").read_text(encoding="utf-8"))
    data["by_id"] = {r["id"]: r for r in data["rules"]}
    return data


def rule(rule_id: str) -> dict[str, Any]:
    r: dict[str, Any] = table()["by_id"][rule_id]
    return r


def class_of(rule_id: str) -> str:
    return str(rule(rule_id)["class"])


@dataclass
class Decision:
    rule_id: str
    trigger_key: str
    tier: str
    queued: list[str] = field(default_factory=list)
    ai_driven: bool = False
    risk: float | None = None
    params: dict[str, Any] = field(default_factory=dict)
    due_days: int | None = None          # overrides the rule's default offset

    @property
    def rule(self) -> dict[str, Any]:
        return rule(self.rule_id)


def appetite_test(cd: ChildData, as_of: date) -> dict[str, Any] | None:
    """Most recent appetite test within the last week (on or before as_of)."""
    tests = [e for e in cd.events if e.get("type") == "appetite_test"
             and 0 <= (as_of - date.fromisoformat(e["date"])).days <= APPETITE_TEST_DAYS]
    return max(tests, key=lambda e: e["date"]) if tests else None


def complication(cd: ChildData, as_of: date) -> bool:
    return any(e.get("type") == "medical_complication" and 0 <= (as_of - date.fromisoformat(e["date"])).days <= 14
               for e in cd.events)


def _absence_start(cd: ChildData, as_of: date) -> date | None:
    dates = [d for d in cd.hcm_dates if d < as_of]
    start = None
    for d in reversed(dates):
        if cd.hcm_present[cd.hcm_dates.index(d)]:
            break
        start = d
    return start


def _rising_candidates(cd: ChildData, a: Assessment) -> list[str]:
    s = a.signals
    out: list[str] = []
    if (s.get("thr_missed_3") or 0) >= 2:
        out.append("R-RISE-THR")
    if s.get("illness_days") is not None and s["illness_days"] <= ILLNESS_DAYS:
        out.append("R-RISE-ILL")
    if (s.get("months_flat") or 0) >= FLAT_MONTHS:
        out.append("R-RISE-FLAT")
    if "attendance" in a.attention:
        out.append("R-RISE-ATT")
    # largest SHAP driver wins; attendance-only signals have no model contribution
    return sorted(out, key=lambda rid: (-a.drivers.get(str(rule(rid)["driver"]), 0.0), rule(rid)["priority"]))


def resolve(cd: ChildData, a: Assessment) -> Decision | None:
    as_of = a.as_of
    mid = (a.latest or {}).get("date", "none")
    latest = cd.latest_valid(as_of)
    mkey = latest.mid if latest is not None else "none"
    queued: list[str] = []
    if "attendance" in a.attention and a.tier not in ("rising", "watch"):
        queued.append("R-RISE-ATT")

    if a.tier == "sam":
        test = appetite_test(cd, as_of)
        oedema = bool(latest and latest.oedema)
        if oedema or complication(cd, as_of) or (test and test.get("result") == "failed"):
            rid = "R-SAM-COMP"
        elif test is None:
            rid = "R-SAM-APPETITE"
        else:
            rid = "R-SAM-PASS"
        tkey = f"{rid}:{mkey}:{test['date'] if test else '-'}"
        params = {"appetite_test": test, "oedema": oedema}
        return Decision(rid, tkey, a.tier, queued, params=params)
    if a.tier == "u6":
        return Decision("R-U6", f"R-U6:{mkey}", a.tier, queued)
    if a.abstain == "dq_pending":
        newest = a.signals.get("newest_reading") or {}
        m = next((m for m in reversed(cd.measurements) if m.on <= as_of and (m.pending or m.status == "block")
                  and (m.superseded_on is None or m.superseded_on > as_of)), None)
        # blocked or same-day reading: re-measure now; an older warned reading: at the next visit
        urgent = m is not None and (m.status == "block" or (as_of - m.on).days <= 1)
        return Decision("R-DQ", f"R-DQ:{m.mid if m else 'none'}", a.tier, queued,
                        params={"reading": newest, "urgent": urgent}, due_days=0 if urgent else DQ_NEXT_VISIT_DAYS)
    if a.tier == "mam":
        return Decision("R-MAM", f"R-MAM:{mkey}", a.tier, queued)
    if a.tier == "rising":
        cands = _rising_candidates(cd, a)
        rid = cands[0] if cands else "R-RISE-GEN"
        return Decision(rid, f"{rid}:{mkey}", a.tier, [*queued, *cands[1:]], ai_driven=a.ai_used, risk=a.risk,
                        params={"drivers": {k: round(v, 3) for k, v in a.drivers.items()}})
    if "attendance" in a.attention:
        start = _absence_start(cd, as_of)
        return Decision("R-RISE-ATT", f"R-RISE-ATT:{start.isoformat() if start else mid}", a.tier, [],
                        risk=a.risk, params={"absent_days": a.signals.get("absent_streak")})
    return None


def virtual_routine(a: Assessment) -> dict[str, Any]:
    r = rule("R-OK")
    nxt = a.as_of + timedelta(days=int(r["due_days"]))
    return {"rule_id": "R-OK", "text_hi": r["text"]["hi"], "text_en": r["text"]["en"], "due": nxt.isoformat(),
            "virtual": True}


# ------------------------------------------------------------------ database side
def active_action(db: Session, child_id: str) -> Action | None:
    return db.scalars(select(Action).where(Action.child_id == child_id, Action.status == "pending")
                      .order_by(Action.id.desc())).first()


def _handled(db: Session, child_id: str, trigger_key: str) -> bool:
    return db.scalars(select(Action.id).where(Action.child_id == child_id, Action.trigger_key == trigger_key)).first() \
        is not None


def _event(action: Action, at: datetime, event: str, by: str, **extra: Any) -> None:
    action.history = [*(action.history or []), {"at": at.isoformat(timespec="seconds"), "event": event, "by": by, **extra}]


def create_action(db: Session, cd: ChildData, sector: str, d: Decision, now: datetime, by: str,
                  due: date | None = None, created_at: datetime | None = None, parent_id: int | None = None,
                  bulk: bool = False) -> Action:
    """Create the action, its ANM hand-off and an audit row. `bulk=True` (seeding) skips the flush,
    hand-off and audit; the caller adds them with `add_handoff` after one flush."""
    r = d.rule
    created = created_at or now
    act = Action(child_id=cd.child_id, awc=cd.awc, rule_id=d.rule_id, trigger_key=d.trigger_key, status="pending",
                 due=due or (created.date() + timedelta(days=int(r["due_days"] if d.due_days is None else d.due_days))),
                 created_at=created,
                 ai_driven=d.ai_driven, risk=d.risk, tier=d.tier, params=d.params, queued=d.queued, history=[],
                 parent_id=parent_id)
    _event(act, created, "created", by, rule=d.rule_id)
    db.add(act)
    if bulk:
        return act
    db.flush()
    add_handoff(db, cd, sector, act)
    audit(db, by, "system" if by == "system" else None, "create", "action", str(act.id),
          "decision table", {"rule": d.rule_id, "child": cd.child_id, "trigger": d.trigger_key}, at=created)
    return act


def add_handoff(db: Session, cd: ChildData, sector: str, act: Action) -> None:
    r = rule(act.rule_id)
    if r.get("handoff"):
        db.add(Handoff(child_id=cd.child_id, awc=cd.awc, sector=sector, action_id=act.id, kind=r["handoff"],
                       status="sent", created_at=act.created_at, ekavach_stub=ekavach_stub(cd, act, r)))


def ekavach_stub(cd: ChildData, act: Action, r: dict[str, Any]) -> dict[str, Any]:
    """The hand-off record that would be posted to eKavach / the ANM's system (not sent anywhere)."""
    return {"stub": True, "system": "eKavach", "resourceType": "ServiceRequest", "status": "active",
            "intent": "order", "code": r["handoff"], "subject": {"poshan_child_id": cd.child_id,
                                                                  "ekavach_ids": cd.sources.get("ekavach", [])},
            "authoredOn": act.created_at.isoformat(timespec="seconds"), "requester": f"AWW {cd.awc}",
            "note": r["text"]["en"]}


def close_action(db: Session, act: Action, status: str, now: datetime, by: str, why: str) -> None:
    act.status, act.closed_at, act.closed_by = status, now, by
    _event(act, now, status, by, why=why)
    if status in ("superseded", "closed"):
        for h in db.scalars(select(Handoff).where(Handoff.action_id == act.id)):
            h.status = "closed"
    audit(db, by, None, status, "action", str(act.id), why, {"rule": act.rule_id, "child": act.child_id}, at=now)


def reconcile(db: Session, cd: ChildData, sector: str, a: Assessment, now: datetime, by: str,
              ai_on: bool = True) -> Action | None:
    """Bring the stored active action in line with today's decision. Returns the active action."""
    d = resolve(cd, a)
    act = active_action(db, cd.child_id)
    if d is None:
        if act is not None and act.rule_id != "R-FU":
            # With AI ranking off the model cannot vouch for a rising action either way: leave it alone.
            if act.ai_driven and not ai_on:
                return act
            close_action(db, act, "closed", now, by, "condition no longer holds")
            return None
        return act
    if act is not None and act.trigger_key == d.trigger_key:
        act.queued = d.queued
        return act
    if _handled(db, cd.child_id, d.trigger_key):
        return act
    if act is not None:
        if act.rule_id == "R-FU" or rule(act.rule_id)["priority"] >= d.rule["priority"] or act.rule_id == d.rule_id \
                or class_of(act.rule_id) == class_of(d.rule_id):
            close_action(db, act, "superseded", now, by, f"superseded by {d.rule_id}")
        else:
            # a higher-priority action is already open: queue this one as "next"
            if d.rule_id not in (act.queued or []):
                act.queued = [*(act.queued or []), d.rule_id]
            return act
    return create_action(db, cd, sector, d, now, by)

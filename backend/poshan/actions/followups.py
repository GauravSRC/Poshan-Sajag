"""Follow-up state machine: pending -> done | not_done(reason) -> re-scheduled.

* done: the action closes; if its rule has `followup_days`, a re-weigh / review follow-up (R-FU) is
  scheduled automatically (e.g. Aarav: re-weigh in 14 days). The ANM hand-off is marked completed.
* not_done(reason): the action stays pending, its due date moves `reschedule_days` ahead and the miss
  is counted. The second miss escalates to the Mukhya Sevika.
Every transition is written to the action's history and to the audit log.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.actions import engine
from poshan.actions.escalation import escalate
from poshan.core.audit import audit
from poshan.core.models import Action, Handoff


class TransitionError(ValueError):
    pass


def reasons() -> dict[str, dict[str, str]]:
    r: dict[str, dict[str, str]] = engine.table()["followup"]["not_done_reasons"]
    return r


def complete(db: Session, act: Action, sector: str, now: datetime, by: str, role: str,
             outcome: dict[str, Any] | None = None) -> Action | None:
    """Mark done. Returns the follow-up action that was scheduled, if any."""
    if act.status != "pending":
        raise TransitionError(f"action {act.id} is {act.status}")
    act.status, act.closed_at, act.closed_by = "done", now, by
    engine._event(act, now, "done", by, **({"outcome": outcome} if outcome else {}))
    for h in db.scalars(select(Handoff).where(Handoff.action_id == act.id)):
        h.status = "completed"
    audit(db, by, role, "complete", "action", str(act.id), "follow-up done", {"rule": act.rule_id,
                                                                            "child": act.child_id}, at=now)
    days = engine.rule(act.rule_id).get("followup_days")
    if not days or act.rule_id == "R-FU":
        return None
    fu = Action(child_id=act.child_id, awc=act.awc, rule_id="R-FU", trigger_key=f"R-FU:{act.id}", status="pending",
                due=now.date() + timedelta(days=int(days)), created_at=now, ai_driven=False, risk=act.risk,
                tier=act.tier, params={"after_rule": act.rule_id}, queued=[], history=[], parent_id=act.id)
    engine._event(fu, now, "created", "system", rule="R-FU", after=act.rule_id)
    db.add(fu)
    db.flush()
    audit(db, "system", "system", "create", "action", str(fu.id), "automatic follow-up",
          {"rule": "R-FU", "child": act.child_id, "parent": act.id}, at=now)
    return fu


def not_done(db: Session, act: Action, sector: str, reason: str, now: datetime, by: str, role: str,
             note: str | None = None) -> Action:
    if act.status != "pending":
        raise TransitionError(f"action {act.id} is {act.status}")
    if reason not in reasons():
        raise TransitionError(f"unknown reason {reason}")
    cfg = engine.table()["followup"]
    act.misses += 1
    act.last_reason = reason
    old_due = act.due
    act.due = max(now.date(), old_due) + timedelta(days=int(cfg["reschedule_days"]))
    engine._event(act, now, "not_done", by, reason=reason, note=note, rescheduled_to=act.due.isoformat())
    audit(db, by, role, "not_done", "action", str(act.id), f"not done: {reason}",
          {"rule": act.rule_id, "child": act.child_id, "misses": act.misses, "due": act.due.isoformat()}, at=now)
    if act.misses >= int(cfg["misses_to_escalate"]):
        escalate(db, act.child_id, act.awc, sector, "MISSED_TWICE", list(cfg["escalate_missed_to"]), now,
                 dedupe=f"MISSED_TWICE:{act.id}", action_id=act.id,
                 detail={"rule": act.rule_id, "misses": act.misses, "last_reason": reason})
    return act

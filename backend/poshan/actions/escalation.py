"""Escalations and the timer sweep.

* MISSED_TWICE      -> Mukhya Sevika (raised by the follow-up state machine on the second miss)
* MAM_NO_GAIN       -> supervisor + ANM review: MAM child whose weight has not gone up over 2 cycles
* SAM_REFERRAL_48H  -> CDPO + ANM: a SAM referral action still pending 48 h after it was raised
                       (the eKavach hand-off stub is attached to the escalation)

The sweep is idempotent (one escalation per dedupe key) and runs lazily on reads, throttled, using the
injectable clock, so timers behave the same on any calendar day and can be tested with a fake clock.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.actions import engine
from poshan.core.audit import audit
from poshan.core.models import Action, Child, Escalation, Handoff, MeasurementRow

SWEEP_EVERY = timedelta(seconds=60)
_last_sweep: datetime | None = None


def escalate(db: Session, child_id: str, awc: str, sector: str, kind: str, to_roles: list[str], now: datetime,
             dedupe: str, action_id: int | None = None, detail: dict[str, Any] | None = None) -> Escalation | None:
    if db.scalars(select(Escalation.id).where(Escalation.dedupe_key == dedupe)).first() is not None:
        return None
    for pending in db.new:
        if isinstance(pending, Escalation) and pending.dedupe_key == dedupe:
            return None
    esc = Escalation(child_id=child_id, awc=awc, sector=sector, action_id=action_id, kind=kind, to_roles=to_roles,
                     status="open", dedupe_key=dedupe, created_at=now, detail=detail or {})
    db.add(esc)
    db.flush()
    audit(db, "system", "system", "escalate", "escalation", str(esc.id), kind,
          {"child": child_id, "to": to_roles, "action": action_id}, at=now)
    return esc


def _weights(db: Session, child_id: str) -> list[tuple[date, float, float | None]]:
    rows = db.execute(select(MeasurementRow.on, MeasurementRow.weight_kg, MeasurementRow.z)
                      .where(MeasurementRow.child_id == child_id, MeasurementRow.status != "block",
                             MeasurementRow.superseded_on.is_(None), MeasurementRow.weight_kg.is_not(None))
                      .order_by(MeasurementRow.on)).all()
    out: list[tuple[date, float, float | None]] = []
    for on, w, z in rows:
        whz = (z or {}).get("whz")
        out.append((on, float(w), None if whz is None else float(whz)))
    return out


def mam_no_gain(db: Session, child_id: str, cycles: int) -> dict[str, Any] | None:
    """No weight gain across the last `cycles` growth-monitoring cycles while wasted."""
    ws = _weights(db, child_id)[-(cycles + 1):]
    if len(ws) < cycles + 1:
        return None
    first, last = ws[0], ws[-1]
    if (last[0] - first[0]).days < 25 * cycles:
        return None
    if first[2] is None or first[2] >= -2:          # the child was already wasted at the start
        return None
    if last[1] > first[1]:
        return None
    return {"from": {"date": first[0].isoformat(), "weight_kg": first[1]},
            "to": {"date": last[0].isoformat(), "weight_kg": last[1]}, "cycles": cycles}


def sweep(db: Session, now: datetime, sectors: dict[str, str], force: bool = False) -> int:
    """Raise timer-based escalations. `sectors` maps AWC -> sector. Returns the number raised."""
    global _last_sweep
    if not force and _last_sweep is not None and abs(now - _last_sweep) < SWEEP_EVERY:
        return 0
    _last_sweep = now
    touched: set[str] = set()
    pending = db.scalars(select(Action).where(Action.status == "pending")).all()
    for act in pending:
        r = engine.rule(act.rule_id)
        esc_cfg = r.get("escalate") or {}
        sector = sectors.get(act.awc, "")
        if esc_cfg.get("after_hours") and now - act.created_at >= timedelta(hours=int(esc_cfg["after_hours"])):
            handoff = db.scalars(select(Handoff).where(Handoff.action_id == act.id)).first()
            hours = round((now - act.created_at).total_seconds() / 3600)
            if escalate(db, act.child_id, act.awc, sector, esc_cfg["kind"], list(esc_cfg["to"]), now,
                        dedupe=f"{esc_cfg['kind']}:{act.id}", action_id=act.id,
                        detail={"rule": act.rule_id, "pending_since": act.created_at.isoformat(timespec="minutes"),
                                "hours_at_escalation": hours,
                                "ekavach_handoff": handoff.ekavach_stub if handoff else None}):
                touched.add(act.child_id)
        if esc_cfg.get("cycles_without_gain"):
            info = mam_no_gain(db, act.child_id, int(esc_cfg["cycles_without_gain"]))
            if info and escalate(db, act.child_id, act.awc, sector, esc_cfg["kind"], list(esc_cfg["to"]), now,
                                 dedupe=f"{esc_cfg['kind']}:{act.child_id}:{info['to']['date']}",
                                 action_id=act.id, detail=info):
                touched.add(act.child_id)
    # bump versions so cached child views pick up the escalation badge
    for c in db.scalars(select(Child).where(Child.id.in_(touched))):
        c.data_version += 1
    return len(touched)


def reset_throttle() -> None:
    global _last_sweep
    _last_sweep = None

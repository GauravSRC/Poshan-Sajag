"""Business operations shared by the REST routers and the offline /sync endpoint.

Each operation takes the caller (already scope-checked), writes an audit row, bumps the child's
data_version so caches refresh, and returns the child's new server state.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.actions import engine, escalation, followups, planner
from poshan.api.security import Principal, allowed_awcs
from poshan.core import flags, store
from poshan.core.audit import audit
from poshan.core.childrec import z_to
from poshan.core.clock import get_clock
from poshan.core.models import AWC, Action, Child, Escalation, Handoff, MeasurementRow
from poshan.dq import guard
from poshan.features.child_data import ChildData
from poshan.providers import chaos
from poshan.risk.assess import Assessment

HEIGHT_CARRY_DAYS = 92
SOURCE_LABELS = {"pt": "Poshan Tracker", "frs": "FRS", "ekavach": "eKavach", "uwin": "U-WIN", "family_id": "Family ID"}
AGE_HI = "माह"


# ------------------------------------------------------------------ small helpers
def _sweep(db: Session) -> None:
    """Lazy, throttled timer sweep (escalations) on reads."""
    if escalation.sweep(db, get_clock().now(), store.sector_map(db)):
        db.commit()


def ai_on(db: Session) -> bool:
    if chaos.is_on("model_unavailable"):
        return False  # rules, data-quality checks and follow-ups carry on without the model
    return flags.is_on(db, "ai_ranking")


def rule_sources(rule: dict[str, Any]) -> list[str]:
    srcs: dict[str, str] = engine.table()["sources"]
    return [srcs[s] for s in rule.get("source", [])]


def action_view(act: Action | None, today: date) -> dict[str, Any] | None:
    if act is None:
        return None
    r = engine.rule(act.rule_id)
    text = r["text"]
    if act.rule_id == "R-FU":
        parent = (act.params or {}).get("after_rule")
        if parent and engine.rule(parent).get("followup_days"):
            text = {"hi": "दोबारा वज़न लें और हाल पूछें", "en": "Re-weigh and check in"}
    if act.rule_id == "R-DQ" and not (act.params or {}).get("urgent", True):
        text = {"hi": "अगली मुलाक़ात पर दोबारा मापें", "en": "Re-measure at the next visit"}
    return {
        "id": act.id, "rule_id": act.rule_id, "class": engine.class_of(act.rule_id), "text_hi": text["hi"],
        "text_en": text["en"], "with": r.get("with"), "due": act.due.isoformat(),
        "overdue_days": max(0, (today - act.due).days), "due_today": act.due == today, "status": act.status,
        "misses": act.misses, "last_reason": act.last_reason, "ai_driven": act.ai_driven,
        "created_at": act.created_at.isoformat(timespec="minutes"), "sources": rule_sources(r),
        "queued": [{"rule_id": q, "text_hi": engine.rule(q)["text"]["hi"], "text_en": engine.rule(q)["text"]["en"]}
                   for q in (act.queued or [])],
        "history": act.history or [],
    }


def child_header(row: Child, cd: ChildData, today: date, awc: AWC | None = None, full: bool = False) -> dict[str, Any]:
    h = {"id": row.id, **store.display_name(row), "sex": row.sex, "awc": row.awc,
         "age_months": round(cd.age_months(today), 1)}
    if full:
        ident = store.identity(row)
        h.update({"dob": row.dob.isoformat(), "mother": ident.get("mother"), "father": ident.get("father"),
                  "father_hi": ident.get("father_deva"), "surname": ident.get("surname"),
                  "village": awc.village if awc else None, "village_hi": awc.village_hi if awc else None,
                  "household": {k: v for k, v in (row.household or {}).items()
                                if k in ("fid_hh_id", "size", "migration", "sibling_sam", "sibling_relation_hi",
                                         "sibling_relation_en", "sibling_sam_year")},
                  "sources": [{"system": k, "label": SOURCE_LABELS.get(k, k), "ids": v}
                              for k, v in (row.sources or {}).items() if v],
                  "lbw": row.lbw, "birth_weight": row.birth_weight})
    return h


def assess_rows(db: Session, rows: list[Child], today: date, on: bool) -> tuple[dict[str, ChildData], dict[str, Assessment]]:
    cds = store.load(db, rows)
    return cds, {r.id: store.assessment(r, cds[r.id], today, on) for r in rows}


# ------------------------------------------------------------------ today list
DRIVER_GROUP = {"thr": "thr", "illness": "illness", "flat": "growth", "attendance": "attendance"}


def list_reason(reasons: list[dict[str, Any]], rule_id: str) -> dict[str, Any] | None:
    """The one reason shown on the list: the one behind the chosen action when there is one."""
    if not reasons:
        return None
    driver = engine.rule(rule_id).get("driver")
    group = DRIVER_GROUP.get(str(driver)) if driver else None
    return next((r for r in reasons if group and r.get("group") == group), reasons[0])
def today_list(db: Session, user: Principal, awc_id: str) -> dict[str, Any]:
    _sweep(db)
    clock = get_clock()
    today = clock.today()
    awc = db.get(AWC, awc_id)
    assert awc is not None
    on = ai_on(db)
    acts = list(db.scalars(select(Action).where(Action.awc == awc_id, Action.status == "pending")))
    rows = {r.id: r for r in db.scalars(select(Child).where(Child.id.in_({a.child_id for a in acts})))}
    cds, assessments = assess_rows(db, list(rows.values()), today, on)
    top, rest = planner.plan(acts, assessments, today, on, awc.capacity)
    supervisor = user.role != "aww"
    items = []
    for i, it in enumerate(top, 1):
        row, a = rows[it.action.child_id], assessments[it.action.child_id]
        ad = a.to_dict(supervisor=supervisor)
        items.append({"rank": i, "class": it.cls, "child": child_header(row, cds[row.id], today),
                      "tier": {k: ad[k] for k in ("tier", "tier_hi", "tier_en", "color", "icon")},
                      "risk_word": ad["risk_word"], "risk_word_hi": ad["risk_word_hi"],
                      "risk": ad.get("risk") if supervisor else None,
                      "reason": list_reason(ad["reasons"], it.action.rule_id),
                      "action": action_view(it.action, today)})
    audit(db, user.id, user.role, "read", "today_list", awc_id, "daily list",
          {"children": [x["child"]["id"] for x in items]})
    db.commit()
    return {"synthetic": True, "awc": awc_id, "village": awc.village, "village_hi": awc.village_hi,
            "date": today.isoformat(), "capacity": awc.capacity, "items": items, "more": len(rest),
            "more_ids": [it.action.child_id for it in rest][:50],
            "ai_ranking": on, "banner": None if on else planner.KILL_SWITCH_BANNER,
            "model_version": store.get_model().version if on else None}


# ------------------------------------------------------------------ child card
def _timeline(row: Child, cd: ChildData, acts: list[Action], escs: list[Escalation]) -> list[dict[str, Any]]:
    tl: list[dict[str, Any]] = []
    for m in cd.measurements:
        tl.append({"date": m.on.isoformat(), "kind": "measurement", "source": "Poshan Tracker",
                   "weight_kg": m.weight_kg, "height_cm": m.height_cm, "muac_mm": m.muac_mm,
                   "whz": None if m.whz is None else round(m.whz, 2), "dq": m.status, "codes": m.dq_codes,
                   "superseded": m.superseded_on is not None})
    for d, got in cd.thr:
        tl.append({"date": d.isoformat(), "kind": "thr", "source": "FRS", "collected": got})
    for d, k in cd.illness:
        tl.append({"date": d.isoformat(), "kind": "illness", "source": "eKavach", "illness": k})
    for due, given in cd.vaccines:
        tl.append({"date": (given or due).isoformat(), "kind": "vaccine", "source": "U-WIN",
                   "given": given is not None, "due": due.isoformat()})
    for e in cd.events:
        tl.append({"date": e["date"], "kind": e.get("type"), "source": SOURCE_LABELS.get(e.get("source", ""),
                                                                                       e.get("by", "AWW")),
                   "detail": e.get("detail"), "result": e.get("result")})
    for a in acts:
        for h in a.history or []:
            tl.append({"date": h["at"][:10], "at": h["at"], "kind": f"action_{h['event']}", "source": "Poshan Sajag",
                       "rule_id": a.rule_id, "reason": h.get("reason")})
    for esc in escs:
        tl.append({"date": esc.created_at.date().isoformat(), "kind": "escalation", "source": "Poshan Sajag",
                   "escalation": esc.kind, "status": esc.status})
    tl.sort(key=lambda x: (x["date"], x.get("at", "")), reverse=True)
    return tl


def child_card(db: Session, user: Principal, row: Child, why: str = "care follow-up") -> dict[str, Any]:
    _sweep(db)
    today = get_clock().today()
    on = ai_on(db)
    cd = store.child(db, row)
    a = store.assessment(row, cd, today, on)
    act = engine.active_action(db, row.id)
    acts = list(db.scalars(select(Action).where(Action.child_id == row.id).order_by(Action.created_at)))
    escs = list(db.scalars(select(Escalation).where(Escalation.child_id == row.id)))
    hand = list(db.scalars(select(Handoff).where(Handoff.child_id == row.id)))
    supervisor = user.role != "aww"
    growth = [{"date": m.on.isoformat(), "weight_kg": m.weight_kg, "height_cm": m.height_cm, "muac_mm": m.muac_mm,
               "whz": None if m.whz is None else round(m.whz, 2),
               "waz": None if m.z is None or m.z.waz is None else round(m.z.waz, 2),
               "haz": None if m.z is None or m.z.haz is None else round(m.z.haz, 2), "dq": m.status}
              for m in cd.measurements if m.valid_at(today)]
    out = {
        "synthetic": True,
        "child": child_header(row, cd, today, db.get(AWC, row.awc), full=True),
        "assessment": a.to_dict(supervisor=supervisor),
        "action": action_view(act, today) if act and (on or not act.ai_driven) else None,
        "routine": engine.virtual_routine(a) if act is None else None,
        "growth": growth,
        "pending_readings": [{"id": m.mid, "date": m.on.isoformat(), "weight_kg": m.weight_kg, "status": m.status,
                              "codes": m.dq_codes} for m in cd.measurements
                             if (m.pending or m.status == "block") and m.superseded_on is None],
        "escalations": [escalation_view(e) for e in escs if e.status != "resolved"],
        "handoffs": [{"id": h.id, "kind": h.kind, "status": h.status, "created_at": h.created_at.isoformat(
            timespec="minutes")} for h in hand],
        "timeline": _timeline(row, cd, acts, escs),
        "ai_ranking": on,
    }
    audit(db, user.id, user.role, "read", "child", row.id, why)
    db.commit()
    return out


# ------------------------------------------------------------------ measurements
def _bump(row: Child) -> None:
    row.data_version += 1


def _priors(cd: ChildData, before: date) -> list[guard.PriorReading]:
    # pending (unconfirmed) and blocked readings are never used as the baseline
    return [guard.PriorReading(m.on, m.weight_kg, m.height_cm) for m in cd.measurements if m.valid and m.on <= before]


def _carry_height(cd: ChildData, on: date) -> float | None:
    for m in reversed(cd.measurements):
        if m.valid and m.height_cm is not None and 0 <= (on - m.on).days <= HEIGHT_CARRY_DAYS:
            return m.height_cm
    return None


def _close_dq(db: Session, row: Child, mid: str, now: datetime, by: str, why: str) -> None:
    for act in db.scalars(select(Action).where(Action.child_id == row.id, Action.status == "pending",
                                               Action.trigger_key == f"R-DQ:{mid}")):
        act.status, act.closed_at, act.closed_by = "done", now, by
        engine._event(act, now, "done", by, why=why)
        audit(db, by, None, "complete", "action", str(act.id), why, {"rule": "R-DQ", "child": row.id}, at=now)


def _satisfy_followup(db: Session, row: Child, now: datetime, by: str) -> None:
    """A valid new reading completes a pending re-weigh follow-up."""
    act = engine.active_action(db, row.id)
    if act is not None and act.rule_id == "R-FU":
        act.status, act.closed_at, act.closed_by = "done", now, by
        engine._event(act, now, "done", by, why="re-weighed")
        audit(db, by, None, "complete", "action", str(act.id), "re-weighed", {"rule": "R-FU", "child": row.id}, at=now)


def _after_write(db: Session, user: Principal, row: Child) -> dict[str, Any]:
    """Re-assess, reconcile the action and return the new state."""
    now, today = get_clock().now(), get_clock().today()
    db.flush()
    _bump(row)
    on = ai_on(db)
    cd = store.child(db, row)
    a = store.assessment(row, cd, today, on)
    sector = store.sector_map(db).get(row.awc, "")
    act = engine.reconcile(db, cd, sector, a, now, user.id, ai_on=on)
    return {"assessment": a.to_dict(supervisor=user.role != "aww"),
            "action": action_view(act, today) if act and (on or not act.ai_driven) else None,
            "routine": engine.virtual_routine(a) if act is None else None}


def _measurement_view(m: MeasurementRow) -> dict[str, Any]:
    return {"id": m.id, "client_id": m.client_id, "date": m.on.isoformat(), "weight_kg": m.weight_kg,
            "height_cm": m.height_cm, "muac_mm": m.muac_mm, "oedema": m.oedema, "status": m.status,
            "codes": m.codes, "confirmed": m.confirmed, "height_carried": m.height_carried,
            "corrects": m.corrects, "superseded": m.superseded_on is not None, "z": m.z}


def record_measurement(db: Session, user: Principal, row: Child, body: dict[str, Any],
                       corrects: MeasurementRow | None = None) -> dict[str, Any]:
    clock = get_clock()
    now, today = clock.now(), clock.today()
    client_id = body.get("client_id")
    if client_id:
        existing = db.scalars(select(MeasurementRow).where(MeasurementRow.client_id == client_id)).first()
        if existing is not None:
            if existing.child_id != row.id:
                raise HTTPException(status_code=409, detail="client_id already used for another child")
            state = _state(db, user, row)
            db.rollback()
            return {"idempotent_replay": True, "measurement": _measurement_view(existing), "dq": None, **state}
    on = date.fromisoformat(body["date"]) if body.get("date") else today
    w, h, muac = body.get("weight_kg"), body.get("height_cm"), body.get("muac_mm")
    oedema = bool(body.get("oedema", False))
    if w is None and h is None and muac is None and not oedema:
        raise HTTPException(status_code=422, detail="at least one of weight, height, MUAC or oedema is needed")
    cd = store.child(db, row)
    carried = None
    if h is None and w is not None:
        carried = _carry_height(cd, on)
    res = guard.check(row.sex, row.dob, guard.Reading(on, w, h if h is not None else carried, muac, oedema),
                      _priors(cd, on), today)
    m = MeasurementRow(id=f"A{uuid.uuid4().hex[:12].upper()}", child_id=row.id, client_id=client_id, on=on,
                       weight_kg=w, height_cm=h, muac_mm=muac, oedema=oedema, status=res.status, codes=res.codes,
                       confirmed=False, superseded_on=None, corrects=corrects.id if corrects else None,
                       height_carried=carried is not None, z=z_to(res.z), source=body.get("source", "app"),
                       created_by=user.id, created_at=now)
    db.add(m)
    if corrects is not None:
        corrects.superseded_on = on
        _close_dq(db, row, corrects.id, now, user.id, "re-measured")
    if res.status == "ok":
        _satisfy_followup(db, row, now, user.id)
    audit(db, user.id, user.role, "create", "measurement", m.id, body.get("why") or "growth monitoring",
          {"child": row.id, "dq": res.status, "codes": res.codes, "corrects": m.corrects, "source": m.source})
    state = _after_write(db, user, row)
    db.commit()
    return {"idempotent_replay": False, "measurement": _measurement_view(m), "dq": res.as_dict(), **state}


def _state(db: Session, user: Principal, row: Child) -> dict[str, Any]:
    today = get_clock().today()
    on = ai_on(db)
    a = store.assessment(row, store.child(db, row), today, on)
    act = engine.active_action(db, row.id)
    return {"assessment": a.to_dict(supervisor=user.role != "aww"),
            "action": action_view(act, today) if act and (on or not act.ai_driven) else None,
            "routine": engine.virtual_routine(a) if act is None else None}


def measurement_scoped(db: Session, user: Principal, mid: str) -> tuple[MeasurementRow, Child]:
    from poshan.api.security import get_child_scoped

    m = db.get(MeasurementRow, mid)
    if m is None:
        raise HTTPException(status_code=404, detail="measurement not found")
    return m, get_child_scoped(db, user, m.child_id)


def confirm_measurement(db: Session, user: Principal, m: MeasurementRow, row: Child) -> dict[str, Any]:
    now = get_clock().now()
    if m.superseded_on is not None:
        raise HTTPException(status_code=409, detail="reading was already replaced")
    if m.status == "block":
        raise HTTPException(status_code=409, detail="a blocked reading must be corrected, not confirmed")
    if m.status == "warn" and not m.confirmed:
        m.confirmed = True
        _close_dq(db, row, m.id, now, user.id, "reading confirmed by worker")
        audit(db, user.id, user.role, "confirm", "measurement", m.id, "worker re-checked and confirmed",
              {"child": row.id, "codes": m.codes})
    state = _after_write(db, user, row)
    db.commit()
    return {"measurement": _measurement_view(m), **state}


# ------------------------------------------------------------------ actions
def action_scoped(db: Session, user: Principal, action_id: int) -> tuple[Action, Child]:
    from poshan.api.security import get_child_scoped

    act = db.get(Action, action_id)
    if act is None:
        raise HTTPException(status_code=404, detail="action not found")
    return act, get_child_scoped(db, user, act.child_id)


def complete_action(db: Session, user: Principal, act: Action, row: Child, body: dict[str, Any]) -> dict[str, Any]:
    now, today = get_clock().now(), get_clock().today()
    sector = store.sector_map(db).get(row.awc, "")
    try:
        if body.get("status", "done") == "done":
            fu = followups.complete(db, act, sector, now, user.id, user.role, outcome=body.get("outcome"))
        else:
            fu = None
            followups.not_done(db, act, sector, body.get("reason") or "other", now, user.id, user.role,
                               note=body.get("note"))
    except followups.TransitionError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    _bump(row)
    db.flush()
    # "updated_action" is the one just transitioned; "action" is the child's active action now
    out = {**_state(db, user, row), "updated_action": action_view(act, today), "followup": action_view(fu, today)}
    db.commit()
    return out


def followup_list(db: Session, user: Principal, awc: str | None) -> dict[str, Any]:
    _sweep(db)
    today = get_clock().today()
    scope = allowed_awcs(db, user)
    awcs = [awc] if awc else scope
    if awc and awc not in scope:
        raise HTTPException(status_code=403, detail="centre outside your scope")
    on = ai_on(db)
    acts = [a for a in db.scalars(select(Action).where(Action.awc.in_(awcs), Action.status == "pending")
                                  .order_by(Action.due, Action.id)) if on or not a.ai_driven]
    rows = {r.id: r for r in db.scalars(select(Child).where(Child.id.in_({a.child_id for a in acts})))}
    out: dict[str, list[dict[str, Any]]] = {"overdue": [], "today": [], "upcoming": []}
    for a in acts:
        bucket = "overdue" if a.due < today else "today" if a.due == today else "upcoming"
        if bucket == "upcoming" and (a.due - today).days > 14:
            continue
        out[bucket].append({"child": {"id": a.child_id, "awc": a.awc, **store.display_name(rows[a.child_id])},
                            "action": action_view(a, today)})
    audit(db, user.id, user.role, "read", "followups", awc or ",".join(scope[:3]), "follow-up list",
          {"n": sum(len(v) for v in out.values())})
    db.commit()
    return {"synthetic": True, "date": today.isoformat(), **out,
            "counts": {k: len(v) for k, v in out.items()}}


# ------------------------------------------------------------------ escalations
def escalation_view(e: Escalation, name: dict[str, str] | None = None) -> dict[str, Any]:
    kinds = engine.table()["escalation_kinds"]
    now = get_clock().now()
    return {"id": e.id, "kind": e.kind, "label_hi": kinds[e.kind]["hi"], "label_en": kinds[e.kind]["en"],
            "child_id": e.child_id, "awc": e.awc, "sector": e.sector, "to_roles": e.to_roles, "status": e.status,
            "created_at": e.created_at.isoformat(timespec="minutes"),
            "age_hours": round((now - e.created_at).total_seconds() / 3600, 1), "detail": e.detail,
            "ack_by": e.ack_by, "resolved_by": e.resolved_by, "note": e.note, **(name or {})}


def visible_escalations(db: Session, user: Principal, include_resolved: bool = False) -> list[Escalation]:
    q = select(Escalation).where(Escalation.awc.in_(allowed_awcs(db, user)))
    if not include_resolved:
        q = q.where(Escalation.status != "resolved")
    escs = list(db.scalars(q.order_by(Escalation.created_at.desc())))
    if user.role == "anm":
        escs = [e for e in escs if "anm" in e.to_roles]
    elif user.role == "aww":
        escs = []
    return escs


def due_within(d: date, days: int) -> date:
    return d + timedelta(days=days)

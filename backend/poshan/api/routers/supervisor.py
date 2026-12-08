"""Supervisor / CDPO / ANM endpoints: dashboards, escalations, capacity, linkage review, hand-offs."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.api import dashboards, service
from poshan.api.security import CurrentUser, Principal, allowed_awcs, check_awc, require
from poshan.core import store
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.db import get_db
from poshan.core.models import AWC, Action, Child, Escalation, Handoff, LinkReview, MeasurementRow
from poshan.core.schemas import CapacityIn, EscalationUpdate, LinkDecision

router = APIRouter(tags=["supervisor"])
DB = Annotated[Session, Depends(get_db)]


@router.get("/sectors/{sector}/dashboard")
def sector_dashboard(sector: str, db: DB, user: Principal = require("supervisor", "cdpo")) -> dict[str, Any]:
    """Centre table (open SAM, overdue, data-quality score, flags), escalation queue and map data."""
    if user.role == "supervisor" and user.sector != sector:
        raise HTTPException(status_code=403, detail="sector outside your scope")
    if db.scalars(select(AWC.id).where(AWC.sector == sector)).first() is None:
        raise HTTPException(status_code=404, detail="sector not found")
    return dashboards.sector_dashboard(db, user, sector)


@router.get("/blocks/{block}/dashboard")
def block_dashboard(block: str, db: DB, user: Principal = require("cdpo", "admin")) -> dict[str, Any]:
    """Block KPIs, weekly report card, sectors, centres (map) and the equity monitor. Aggregates only."""
    if block != user.block:
        raise HTTPException(status_code=403, detail="block outside your scope")
    return dashboards.block_dashboard(db, user, block)


@router.get("/escalations")
def escalations(user: CurrentUser, db: DB, include_resolved: bool = False) -> dict[str, Any]:
    escs = service.visible_escalations(db, user, include_resolved)
    names = {c.id: store.display_name(c) for c in db.scalars(select(Child).where(Child.id.in_({e.child_id for e in escs})))}
    audit(db, user.id, user.role, "read", "escalations", user.sector or user.block, "escalation queue",
          {"n": len(escs)})
    db.commit()
    return {"synthetic": True, "escalations": [service.escalation_view(e, names.get(e.child_id)) for e in escs]}


def _escalation(db: Session, user: Principal, esc_id: int) -> Escalation:
    e = db.get(Escalation, esc_id)
    if e is None or e not in service.visible_escalations(db, user, include_resolved=True):
        raise HTTPException(status_code=404, detail="escalation not found")
    return e


@router.post("/escalations/{esc_id}/ack")
def ack(esc_id: int, body: EscalationUpdate, db: DB,
        user: Principal = require("supervisor", "cdpo", "anm")) -> dict[str, Any]:
    e = _escalation(db, user, esc_id)
    if e.status == "resolved":
        raise HTTPException(status_code=409, detail="already resolved")
    now = get_clock().now()
    e.status, e.ack_at, e.ack_by = "ack", now, user.id
    if body.note:
        e.note = body.note
    audit(db, user.id, user.role, "ack", "escalation", str(e.id), "escalation acknowledged", {"note": body.note})
    db.commit()
    return service.escalation_view(e)


@router.post("/escalations/{esc_id}/resolve")
def resolve(esc_id: int, body: EscalationUpdate, db: DB,
            user: Principal = require("supervisor", "cdpo", "anm")) -> dict[str, Any]:
    e = _escalation(db, user, esc_id)
    now = get_clock().now()
    e.status, e.resolved_at, e.resolved_by = "resolved", now, user.id
    if e.ack_at is None:
        e.ack_at, e.ack_by = now, user.id
    if body.note:
        e.note = body.note
    audit(db, user.id, user.role, "resolve", "escalation", str(e.id), "escalation resolved", {"note": body.note})
    db.commit()
    return service.escalation_view(e)


@router.put("/awc/{awc}/capacity")
def set_capacity(awc: str, body: CapacityIn, db: DB, user: Principal = require("supervisor", "cdpo")) -> dict[str, Any]:
    """Daily list size k for one centre (set by the supervisor)."""
    check_awc(db, user, awc)
    a = db.get(AWC, awc)
    assert a is not None
    old = a.capacity
    a.capacity = body.capacity
    audit(db, user.id, user.role, "update", "awc_capacity", awc, "daily capacity", {"from": old, "to": body.capacity})
    db.commit()
    return {"awc": awc, "capacity": a.capacity}


@router.get("/linkage/review")
def linkage_review(db: DB, user: Principal = require("supervisor", "cdpo", "aww")) -> dict[str, Any]:
    """Uncertain record pairs ("क्या यह वही बच्चा है?") in the caller's scope."""
    scope = allowed_awcs(db, user)
    cards = list(db.scalars(select(LinkReview).where(LinkReview.awc.in_(scope)).order_by(LinkReview.card_id)))
    audit(db, user.id, user.role, "read", "link_review", ",".join(scope[:3]), "linkage review", {"n": len(cards)})
    db.commit()
    return {"synthetic": True, "pending": [dict(c.card, awc=c.awc) for c in cards if c.decision is None],
            "decided": [{"card_id": c.card_id, "decision": c.decision, "decided_by": c.decided_by}
                        for c in cards if c.decision is not None]}


def _merge(db: Session, user: Principal, card: dict[str, Any]) -> dict[str, Any]:
    """'Same child': move the other record's history onto the enrolled child."""
    left = db.get(Child, card["left_child"])
    if left is None:
        return {"merged": False}
    now = get_clock().now()
    right = db.get(Child, card["right_child"]) if card.get("right_child") else None
    if right is None:
        srcs = dict(left.sources or {})
        for sid in card.get("right_src_ids", []):
            sys_key = {"PT": "pt", "FRS": "frs", "EKV": "ekavach", "UWN": "uwin", "FID": "family_id"}.get(sid.split("-")[0])
            if sys_key and sid not in srcs.get(sys_key, []):
                srcs[sys_key] = [*srcs.get(sys_key, []), sid]
        left.sources = srcs
        left.data_version += 1
        return {"merged": True, "linked_records": card.get("right_src_ids", [])}
    for m in db.scalars(select(MeasurementRow).where(MeasurementRow.child_id == right.id)):
        m.child_id = left.id
    srcs = {k: list(v) for k, v in (left.sources or {}).items()}
    for k, v in (right.sources or {}).items():
        srcs[k] = sorted({*srcs.get(k, []), *v})
    left.sources = srcs
    left.thr = sorted({tuple(x) for x in [*(left.thr or []), *(right.thr or [])]})  # type: ignore[assignment]
    left.illness = sorted({tuple(x) for x in [*(left.illness or []), *(right.illness or [])]})  # type: ignore[assignment]
    left.events = [*(left.events or []), *(right.events or [])]
    for act in db.scalars(select(Action).where(Action.child_id == right.id, Action.status == "pending")):
        act.status, act.closed_at, act.closed_by = "closed", now, user.id
    right.merged_into = left.id
    left.data_version += 1
    right.data_version += 1
    return {"merged": True, "merged_child": right.id}


@router.post("/linkage/pairs/{card_id}/decision")
def link_decision(card_id: str, body: LinkDecision, db: DB,
                  user: Principal = require("supervisor", "cdpo", "aww")) -> dict[str, Any]:
    c = db.get(LinkReview, card_id)
    if c is None or c.awc not in allowed_awcs(db, user):
        raise HTTPException(status_code=404, detail="review card not found")
    if c.decision is not None and c.decision != "skip":
        raise HTTPException(status_code=409, detail=f"already decided: {c.decision}")
    c.decision, c.decided_by, c.decided_at = body.decision, user.id, get_clock().now()
    effect = _merge(db, user, c.card) if body.decision == "same" else {"merged": False}
    audit(db, user.id, user.role, "decide", "link_review", card_id, "record linkage review",
          {"decision": body.decision, **effect})
    db.commit()
    return {"card_id": card_id, "decision": body.decision, **effect}


@router.get("/handoffs")
def handoffs(db: DB, user: Principal = require("anm", "supervisor", "cdpo")) -> dict[str, Any]:
    """ANM queue: referral / check hand-offs with the eKavach record that would be sent (stub)."""
    scope = allowed_awcs(db, user)
    rows = list(db.scalars(select(Handoff).where(Handoff.awc.in_(scope)).order_by(Handoff.created_at.desc())))
    names = {c.id: store.display_name(c) for c in db.scalars(select(Child).where(Child.id.in_({h.child_id for h in rows})))}
    audit(db, user.id, user.role, "read", "handoffs", user.sector or user.block, "health hand-off queue",
          {"n": len(rows)})
    db.commit()
    now = get_clock().now()
    return {"synthetic": True, "handoffs": [
        {"id": h.id, "child_id": h.child_id, **names.get(h.child_id, {}), "awc": h.awc, "kind": h.kind,
         "status": h.status, "created_at": h.created_at.isoformat(timespec="minutes"),
         "age_hours": round((now - h.created_at).total_seconds() / 3600, 1), "ekavach_stub": h.ekavach_stub}
        for h in rows]}

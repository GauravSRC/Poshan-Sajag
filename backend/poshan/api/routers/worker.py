"""Worker endpoints: today's list, Child-360 card, measurements, actions, follow-ups and offline sync."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session

from poshan.api import service
from poshan.api.security import CurrentUser, Principal, check_awc, get_child_scoped, require
from poshan.core import store
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.db import get_db
from poshan.core.models import SyncLog
from poshan.core.schemas import ActionComplete, CorrectionIn, MeasurementIn, SyncIn, SyncMutation

router = APIRouter(tags=["worker"])
DB = Annotated[Session, Depends(get_db)]
WRITERS = ("aww",)


def purpose(request: Request, default: str) -> str:
    """Why the record is being opened (sent by the app as X-Purpose); stored in the audit log."""
    return (request.headers.get("x-purpose") or default)[:120]


@router.get("/awc/{awc}/today")
def today(awc: str, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Today's ranked list for one centre, capped at the centre's capacity."""
    check_awc(db, user, awc)
    return service.today_list(db, user, awc)


@router.get("/awc/{awc}/children")
def roster(awc: str, user: CurrentUser, db: DB) -> dict[str, Any]:
    """All children of a centre with their tier (for the register and search)."""
    check_awc(db, user, awc)
    today_ = get_clock().today()
    on = service.ai_on(db)
    rows = store.children_in(db, [awc])
    cds, assessments = service.assess_rows(db, rows, today_, on)
    out = []
    for r in rows:
        a = assessments[r.id].to_dict(supervisor=user.role != "aww")
        out.append({"child": service.child_header(r, cds[r.id], today_),
                    "tier": {k: a[k] for k in ("tier", "tier_hi", "tier_en", "color", "icon")},
                    "latest": a["latest"]})
    audit(db, user.id, user.role, "read", "roster", awc, "centre register", {"n": len(out)})
    db.commit()
    return {"synthetic": True, "awc": awc, "children": out}


@router.get("/children/{child_id}")
def child(child_id: str, request: Request, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Child-360: header, tier, risk word (percentage for supervisors), reasons, action, growth, timeline."""
    row = get_child_scoped(db, user, child_id)
    return service.child_card(db, user, row, purpose(request, "care follow-up"))


@router.post("/children/{child_id}/measurements")
def add_measurement(child_id: str, body: MeasurementIn, db: DB,
                    user: Principal = require(*WRITERS)) -> dict[str, Any]:
    """Record a reading (idempotent via client_id) -> data-quality check, z-scores, tier, risk, action."""
    row = get_child_scoped(db, user, child_id)
    return service.record_measurement(db, user, row, body.model_dump(mode="json"))


@router.post("/measurements/{mid}/confirm")
def confirm(mid: str, db: DB, user: Principal = require(*WRITERS)) -> dict[str, Any]:
    """The worker re-checked a suspicious (warn) reading and confirms it is right."""
    m, row = service.measurement_scoped(db, user, mid)
    return service.confirm_measurement(db, user, m, row)


@router.post("/measurements/{mid}/correct")
def correct(mid: str, body: CorrectionIn, db: DB, user: Principal = require(*WRITERS)) -> dict[str, Any]:
    """Replace a suspicious or blocked reading with a re-measured one (same date)."""
    m, row = service.measurement_scoped(db, user, mid)
    if m.superseded_on is not None:
        raise HTTPException(status_code=409, detail="reading was already replaced")
    data = body.model_dump(mode="json")
    if data.get("weight_kg") is None and data.get("height_cm") is None and data.get("muac_mm") is None:
        raise HTTPException(status_code=422, detail="give the re-measured value")
    data["date"] = m.on.isoformat()
    for k, attr in (("height_cm", "height_cm"), ("muac_mm", "muac_mm")):
        if data.get(k) is None:
            data[k] = getattr(m, attr)
    return service.record_measurement(db, user, row, data, corrects=m)


@router.post("/actions/{action_id}/complete")
def complete(action_id: int, body: ActionComplete, db: DB, user: Principal = require(*WRITERS)) -> dict[str, Any]:
    """हो गया (done) or नहीं हो पाया (not done, with a reason -> re-scheduled; 2 misses escalate)."""
    act, row = service.action_scoped(db, user, action_id)
    return service.complete_action(db, user, act, row, body.model_dump(mode="json"))


@router.get("/followups")
def followups(user: CurrentUser, db: DB, awc: str | None = None) -> dict[str, Any]:
    """Overdue, due today and upcoming (14 days) follow-ups in the caller's scope."""
    if user.role == "admin":
        raise HTTPException(status_code=403, detail="this role cannot open child records")
    return service.followup_list(db, user, awc)


def _apply(db: Session, user: Principal, m: SyncMutation) -> dict[str, Any]:
    p = dict(m.payload)
    if m.kind == "measurement":
        if not m.child_id:
            raise HTTPException(status_code=422, detail="child_id is required")
        row = get_child_scoped(db, user, m.child_id)
        body = MeasurementIn(**{**p, "client_id": m.client_id}).model_dump(mode="json")
        return service.record_measurement(db, user, row, body)
    if m.kind in ("confirm", "correct"):
        if not m.measurement_id:
            raise HTTPException(status_code=422, detail="measurement_id is required")
        meas, row = service.measurement_scoped(db, user, m.measurement_id)
        if m.kind == "confirm":
            return service.confirm_measurement(db, user, meas, row)
        body = CorrectionIn(**{**p, "client_id": m.client_id}).model_dump(mode="json")
        body["date"] = meas.on.isoformat()
        for k in ("height_cm", "muac_mm"):
            if body.get(k) is None:
                body[k] = getattr(meas, k)
        return service.record_measurement(db, user, row, body, corrects=meas)
    if m.action_id is None:
        raise HTTPException(status_code=422, detail="action_id is required")
    act, row = service.action_scoped(db, user, m.action_id)
    return service.complete_action(db, user, act, row, ActionComplete(**p).model_dump(mode="json"))


@router.post("/sync")
def sync(body: SyncIn, db: DB, user: Principal = require(*WRITERS)) -> dict[str, Any]:
    """Replay offline mutations in order. Each is idempotent by client_id; returns the fresh server state."""
    results = []
    for m in body.mutations:
        done = db.get(SyncLog, m.client_id)
        if done is not None:
            results.append({"client_id": m.client_id, "ok": True, "replay": True, "result": done.result})
            continue
        try:
            res = _apply(db, user, m)
            summary = {k: res.get(k) for k in ("measurement", "dq", "action", "followup") if k in res}
            db.add(SyncLog(client_id=m.client_id, user_id=user.id, kind=m.kind, at=get_clock().now(),
                           result=summary))
            db.commit()
            results.append({"client_id": m.client_id, "ok": True, "replay": False, "result": res})
        except HTTPException as e:
            db.rollback()
            results.append({"client_id": m.client_id, "ok": False, "status": e.status_code, "error": e.detail})
        except (ValidationError, ValueError) as e:
            db.rollback()
            results.append({"client_id": m.client_id, "ok": False, "status": 422, "error": str(e)[:300]})
    state = service.today_list(db, user, user.awc) if user.awc else None
    return {"results": results, "today": state, "server_time": get_clock().now().isoformat(timespec="seconds")}

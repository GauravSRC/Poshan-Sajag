"""Integrity review: signals for the caller's centres, decisions and explanations, and monthly spot checks.

Supervisors and CDPOs see their scope; a worker sees the same flags for their own centre and can explain them.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.api.security import Principal, allowed_awcs, get_child_scoped, require
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.db import get_db
from poshan.core.models import AWC, IntegrityReview, MeasurementRow, SpotCheck
from poshan.integrity import service, signals
from poshan.privacy.pii import reject_aadhaar

router = APIRouter(tags=["integrity"])
DB = Annotated[Session, Depends(get_db)]
CHECKED = {
    "hi": "क्या जाँचा जाता है: वज़न का गोल होना, एक-सा वज़न, एक साथ या पुरानी तारीख़ की प्रविष्टियाँ, सुधार, राशन का हिसाब, "
          "बाकी माप और रेफ़रल। कोई भी चिन्ह आरोप नहीं है और अपने-आप कोई दंड नहीं होता।",
    "en": "What is checked: rounding, repeated values, bulk or back-dated entry, corrections, ration records, missing "
          "measurements and referrals. A flag is not an accusation and nothing is penalised automatically.",
}


def _reviews(db: Session, keys: list[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in db.scalars(select(IntegrityReview).where(IntegrityReview.flag_key.in_(keys)).order_by(IntegrityReview.id)):
        out.setdefault(r.flag_key, []).append({"status": r.status, "note": r.note, "by": r.by, "role": r.role,
                                               "at": r.at.isoformat(timespec="seconds")})
    return out


@router.get("/integrity")
def integrity(db: DB, user: Principal = require("aww", "supervisor", "cdpo")) -> dict[str, Any]:
    awcs = allowed_awcs(db, user)
    centres = service.load(db, awcs)
    now = get_clock().now()
    peers = signals.peer_percentiles(centres, now)
    flags = [f.as_dict() for c in centres for f in signals.centre_flags(c, now)]
    history = _reviews(db, [f["key"] for f in flags])
    for f in flags:
        events = history.get(f["key"], [])
        f["history"] = events
        decisions = [e["status"] for e in events if e["status"] != "explanation"]
        f["status"] = decisions[-1] if decisions else "open"
    flags.sort(key=lambda f: (f["status"] != "open", f["severity"] != "high", f["awc"], f["code"]))
    audit(db, user.id, user.role, "read", "integrity", user.sector or user.awc or user.block, "record review",
          {"flags": len(flags)})
    db.commit()
    return {"synthetic": True, "checked": CHECKED, "flags": flags, "peers": peers,
            "high": sum(f["severity"] == "high" and f["status"] == "open" for f in flags)}


class ReviewIn(BaseModel):
    status: Literal["field_visit", "explained", "confirmed", "explanation"]
    note: str | None = Field(default=None, max_length=280)
    _no_aadhaar = field_validator("note")(reject_aadhaar)


@router.post("/integrity/flags/{awc}/{code}")
def review(awc: str, code: str, body: ReviewIn, db: DB,
           user: Principal = require("aww", "supervisor", "cdpo")) -> dict[str, Any]:
    """A supervisor records a decision; a worker adds an explanation. Both are audited."""
    if awc not in allowed_awcs(db, user):
        raise HTTPException(403, detail="centre outside your scope")
    if (user.role == "aww") != (body.status == "explanation"):
        raise HTTPException(403, detail="workers add explanations; supervisors record decisions")
    if body.status in ("explained", "explanation") and not (body.note or "").strip():
        raise HTTPException(422, detail="a reason is required")
    now = get_clock().now()
    key = f"{awc}:{code[:24]}"
    db.add(IntegrityReview(flag_key=key, awc=awc, status=body.status, note=body.note, by=user.id, role=user.role,
                           at=now))
    audit(db, user.id, user.role, "update", "integrity_flag", key, "integrity review", {"status": body.status})
    db.commit()
    return {"key": key, "history": _reviews(db, [key])[key]}


@router.get("/integrity/spot-check/{awc}")
def spot_list(awc: str, db: DB, user: Principal = require("supervisor", "cdpo")) -> dict[str, Any]:
    """This month's random children to re-measure, with agreement so far."""
    if db.get(AWC, awc) is None or awc not in allowed_awcs(db, user):
        raise HTTPException(403, detail="centre outside your scope")
    today = get_clock().today()
    month = f"{today:%Y-%m}"
    centre = service.load(db, [awc])[0]
    done = {s.child_id: s for s in db.scalars(select(SpotCheck).where(SpotCheck.awc == awc, SpotCheck.month == month))}
    rows = []
    for cid in service.spot_check_children(centre.child_ids, today):
        s = done.get(cid)
        rows.append({"child_id": cid, "done": s is not None,
                     "supervisor_kg": s.supervisor_kg if s else None, "worker_kg": s.worker_kg if s else None})
    compared = [(s.supervisor_kg, s.worker_kg) for s in done.values() if s.worker_kg is not None]
    agree = sum(abs(a - b) <= service.AGREEMENT_KG + 1e-9 for a, b in compared)
    db.rollback()
    return {"awc": awc, "month": month, "children": rows, "tolerance_kg": service.AGREEMENT_KG,
            "compared": len(compared), "agreement": round(agree / len(compared), 3) if compared else None}


class SpotIn(BaseModel):
    weight_kg: float = Field(ge=0.5, le=40)


@router.post("/integrity/spot-check/{child_id}")
def spot_record(child_id: str, body: SpotIn, db: DB,
                user: Principal = require("supervisor", "cdpo")) -> dict[str, Any]:
    """Record the supervisor's own reading. It is kept beside the worker's value and never replaces it."""
    child = get_child_scoped(db, user, child_id)
    now = get_clock().now()
    month = f"{now:%Y-%m}"
    latest = db.scalars(select(MeasurementRow).where(MeasurementRow.child_id == child_id,
                                                     MeasurementRow.weight_kg.is_not(None),
                                                     MeasurementRow.superseded_on.is_(None))
                        .order_by(MeasurementRow.on.desc(), MeasurementRow.id.desc())).first()
    row = db.get(SpotCheck, (child_id, month))
    if row is None:
        row = SpotCheck(child_id=child_id, month=month, awc=child.awc)
        db.add(row)
    row.supervisor_kg, row.worker_kg = body.weight_kg, latest.weight_kg if latest else None
    row.by, row.at = user.id, now
    audit(db, user.id, user.role, "create", "spot_check", child_id, "supervisor re-measurement")
    db.commit()
    return {"child_id": child_id, "month": month, "supervisor_kg": row.supervisor_kg, "worker_kg": row.worker_kg}

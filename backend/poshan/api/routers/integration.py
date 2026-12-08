"""Path to production: source schemas, CSV import with validation report, FHIR export sketch."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.api.security import CurrentUser, Principal, get_child_scoped, require
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.db import get_db
from poshan.core.models import MeasurementRow
from poshan.integration import adapters, fhir

router = APIRouter(tags=["integration"])
DB = Annotated[Session, Depends(get_db)]
MAX_BYTES = 1_000_000


@router.get("/integration/schemas")
def schemas() -> dict[str, Any]:
    """Assumed source schemas (pending official data dictionaries)."""
    return adapters.describe()


@router.post("/integration/import/{source}")
async def import_csv(source: str, request: Request, db: DB, dry_run: bool = True,
                     user: Principal = require("admin", "cdpo")) -> dict[str, Any]:
    """Body: CSV text. Returns the validation report; with dry_run=false valid rows are staged."""
    if source not in adapters.SOURCES:
        raise HTTPException(status_code=404, detail="unknown source")
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="file too large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise HTTPException(status_code=422, detail="CSV must be UTF-8") from e
    rows, report = adapters.validate(source, text)
    report["dry_run"] = dry_run
    if not dry_run:
        report["upsert"] = adapters.upsert(db, source, rows, get_clock().now())
        audit(db, user.id, user.role, "import", "integration", source, "source import",
              {"valid": report["valid"], "rejected": report["rejected_rows"]})
        db.commit()
    return report


@router.get("/children/{child_id}/fhir")
def child_fhir(child_id: str, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Growth readings as a FHIR R4 Bundle of Observations (sketch)."""
    row = get_child_scoped(db, user, child_id)
    q = select(MeasurementRow).where(MeasurementRow.child_id == row.id, MeasurementRow.superseded_on.is_(None),
                                     (MeasurementRow.status == "ok") | MeasurementRow.confirmed).order_by(MeasurementRow.on)
    readings = [{"date": m.on.isoformat(), "weight_kg": m.weight_kg, "height_cm": m.height_cm, "muac_mm": m.muac_mm}
                for m in db.scalars(q)]
    audit(db, user.id, user.role, "export", "child", row.id, "FHIR export")
    db.commit()
    return fhir.bundle(row.id, readings)

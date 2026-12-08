"""Load centre records for the signals, plant the synthetic demo patterns and pick spot-check children."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.core.models import Child, Handoff, MeasurementRow, RationLedger
from poshan.integrity.signals import CentreData, Ration, Reading

SPOT_CHECK_PER_CENTRE = 5
AGREEMENT_KG = 0.2
# synthetic centres with deliberately planted patterns; used only to seed and to score detection
PLANTED = {"AWC-12": "rounded weights (generator) and ration records that do not match",
           "AWC-18": "readings entered in one late-night burst, weeks after their dates"}


def load(db: Session, awcs: Sequence[str]) -> list[CentreData]:
    children: dict[str, list[str]] = defaultdict(list)
    awc_of: dict[str, str] = {}
    for cid, awc in db.execute(select(Child.id, Child.awc).where(Child.awc.in_(awcs), Child.merged_into.is_(None))):
        children[awc].append(cid)
        awc_of[cid] = awc
    readings: dict[str, list[Reading]] = defaultdict(list)
    m = MeasurementRow
    cols = select(m.id, m.child_id, m.on, m.weight_kg, m.muac_mm, m.status, m.confirmed, m.corrects, m.z,
                  m.created_at).join(Child, Child.id == m.child_id).where(Child.awc.in_(awcs))
    for row in db.execute(cols):
        if row.child_id in awc_of:
            readings[awc_of[row.child_id]].append(Reading(
                row.id, row.child_id, row.on, row.weight_kg, row.muac_mm, row.status, row.confirmed, row.corrects,
                (row.z or {}).get("whz"), row.created_at))
    ledger: dict[str, list[Ration]] = defaultdict(list)
    for r in db.scalars(select(RationLedger).where(RationLedger.awc.in_(awcs)).order_by(RationLedger.month)):
        ledger[r.awc].append(Ration(r.month, r.received, r.issued, r.face_verified))
    waiting: dict[str, list[tuple[str, datetime]]] = defaultdict(list)
    for h in db.scalars(select(Handoff).where(Handoff.awc.in_(awcs), Handoff.status == "sent",
                                              Handoff.kind == "nrc_referral")):
        waiting[h.awc].append((h.child_id, h.created_at))
    return [CentreData(a, sorted(children[a]), readings[a], ledger[a], waiting[a]) for a in sorted(awcs)]


def _months_back(today: date, n: int) -> str:
    y, mth = today.year, today.month - n
    while mth <= 0:
        y, mth = y - 1, mth + 12
    return f"{y}-{mth:02d}"


def seed_demo(db: Session, today: date) -> None:
    """Synthetic ration ledger for every centre, plus the planted patterns. No measured value is changed."""
    counts: dict[str, int] = defaultdict(int)
    for awc in db.scalars(select(Child.awc)):
        counts[awc] += 1
    for awc, n in sorted(counts.items()):
        for back in (3, 2, 1):
            wobble = int(hashlib.sha256(f"{awc}:{back}".encode()).hexdigest()[:4], 16) % 4
            issued, received, verified = n - wobble, n, n - wobble - wobble % 2
            if awc == "AWC-12":
                verified = round(issued * 0.55)
                if back == 1:
                    issued = received + 6
            db.add(RationLedger(awc=awc, month=_months_back(today, back), received=received, issued=issued,
                                face_verified=verified))
    # entry times: one burst at night, long after the dates the readings carry
    rows = list(db.scalars(select(MeasurementRow).join(Child, Child.id == MeasurementRow.child_id)
                           .where(Child.awc == "AWC-18", MeasurementRow.on >= today - timedelta(days=100),
                                  MeasurementRow.on <= today - timedelta(days=20))
                           .order_by(MeasurementRow.on, MeasurementRow.id).limit(40)))
    start = datetime.combine(today - timedelta(days=1), time(23, 10))
    for i, row in enumerate(rows):
        row.created_at = start + timedelta(seconds=6 * i)
        row.created_by = "aww-18"


def spot_check_children(child_ids: Sequence[str], today: date, k: int = SPOT_CHECK_PER_CENTRE) -> list[str]:
    """The same pseudo-random children for everyone during a month; applies to every centre alike."""
    month = f"{today:%Y-%m}"
    return sorted(child_ids, key=lambda c: hashlib.sha256(f"spot:{month}:{c}".encode()).hexdigest())[:k]

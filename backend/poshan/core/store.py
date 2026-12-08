"""Load Child-360 records from the database as ChildData, with small in-process caches.

Every write to a child bumps `children.data_version`, so a cached record or assessment is reused only
while the stored data is unchanged. Assessments are also keyed by date, the AI flag and the model
version. Decrypted identities are cached per child (they do not change after seeding).
"""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from poshan.core.childrec import child_data
from poshan.core.models import AWC, Child, MeasurementRow
from poshan.features.child_data import ChildData
from poshan.privacy.crypto import decrypt_json
from poshan.risk.assess import Assessment, assess
from poshan.risk.model import get_model

_lock = threading.Lock()
_children: dict[str, tuple[int, ChildData]] = {}
# latest assessment per (child, AI flag): bounded at 2 x children, stale versions are replaced
_assessments: dict[tuple[str, bool], tuple[tuple[int, date, str], Assessment]] = {}
_identity: dict[str, dict[str, Any]] = {}


def clear() -> None:
    with _lock:
        _children.clear()
        _assessments.clear()
        _identity.clear()


def _record(c: Child) -> dict[str, Any]:
    return {"id": c.id, "awc": c.awc, "sex": c.sex, "dob": c.dob.isoformat(), "lbw": c.lbw,
            "birth_weight": c.birth_weight, "household": c.household, "sources": c.sources, "thr": c.thr,
            "illness": c.illness, "vaccines": c.vaccines, "hcm": c.hcm, "events": c.events}


LIGHT = (Child.id, Child.awc, Child.sex, Child.dob, Child.data_version, Child.identity_enc,
         Child.audit_social_group, Child.merged_into)


def load(db: Session, children: Iterable[Child]) -> dict[str, ChildData]:
    rows = list(children)
    with _lock:
        missing = [c for c in rows if _children.get(c.id, (-1,))[0] != c.data_version]
    if missing:
        ms: dict[str, list[dict[str, Any]]] = defaultdict(list)
        ids = [c.id for c in missing]
        # rows may have been loaded light (JSON columns deferred): fetch the full rows for misses in bulk
        full = {c.id: c for i in range(0, len(ids), 500)
                for c in db.scalars(select(Child).where(Child.id.in_(ids[i:i + 500]))
                                    .execution_options(populate_existing=True))}
        missing = [full[c.id] for c in missing]
        for i in range(0, len(ids), 500):
            for m in db.scalars(select(MeasurementRow).where(MeasurementRow.child_id.in_(ids[i:i + 500]))):
                ms[m.child_id].append(m.as_record())
        fresh = {c.id: (c.data_version, child_data(_record(c), ms.get(c.id, []))) for c in missing}
        with _lock:
            _children.update(fresh)
    with _lock:
        return {c.id: _children[c.id][1] for c in rows}


def child(db: Session, row: Child) -> ChildData:
    return load(db, [row])[row.id]


def assessment(row: Child, cd: ChildData, as_of: date, ai_on: bool) -> Assessment:
    model = get_model()
    stamp = (row.data_version, as_of, model.version)
    with _lock:
        hit = _assessments.get((row.id, ai_on))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    a = assess(cd, as_of, model, use_model=ai_on)
    with _lock:
        _assessments[(row.id, ai_on)] = (stamp, a)
    return a


def identity(row: Child) -> dict[str, Any]:
    with _lock:
        hit = _identity.get(row.id)
    if hit is None:
        hit = decrypt_json(row.identity_enc)
        with _lock:
            _identity[row.id] = hit
    return hit


def display_name(row: Child) -> dict[str, str]:
    ident = identity(row)
    hi = ident.get("given_deva") or ident.get("given_latin") or row.id
    en = ident.get("given_latin") or row.id
    return {"name_hi": str(hi), "name_en": str(en)}


def children_in(db: Session, awcs: Iterable[str]) -> list[Child]:
    """Children of the given centres, loaded light: the JSON history columns load only on a cache miss."""
    return list(db.scalars(select(Child).options(load_only(*LIGHT))
                           .where(Child.awc.in_(list(awcs)), Child.merged_into.is_(None)).order_by(Child.id)))


def sector_map(db: Session) -> dict[str, str]:
    return {a.id: a.sector for a in db.scalars(select(AWC))}

"""Audit trail: one row for every child read and every write (who, role, what, when, why).

Rows form a hash chain: each stores the previous row's hash, so editing or deleting a row is detectable.
Rows are written when their transaction commits. A single head row is updated first, which takes the write
lock and keeps concurrent writers in one chain.

The chain covers a digest of `detail`, so retention can blank old detail text without breaking it.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import event, select, update
from sqlalchemy.orm import Session, SessionTransaction

from poshan.core.clock import get_clock
from poshan.core.logging import request_id_var
from poshan.core.models import AuditHead, AuditLog

GENESIS = "0" * 64
PURGED = {"purged": True}


def _sha(value: object) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def detail_digest(detail: dict[str, Any] | None) -> str:
    return _sha(json.loads(json.dumps(detail or {})))  # as it will read back from the database


def row_hash(prev: str, row: AuditLog) -> str:
    return _sha([prev, row.at.isoformat(), row.user_id, row.role, row.verb, row.entity, row.entity_id, row.why,
                 row.request_id, row.detail_hash])


_PENDING = "audit_pending"


def _head(db: Session) -> AuditHead:
    # a write before the read: no other transaction can move the head until this one ends
    touched = db.execute(update(AuditHead).where(AuditHead.id == 1).values(n=AuditHead.n + 1))
    if not getattr(touched, "rowcount", 0):
        db.add(AuditHead(id=1, n=1, hash=GENESIS))
        db.flush()
    head = db.get(AuditHead, 1, populate_existing=True)
    assert head is not None
    return head


def audit(db: Session, user_id: str, role: str | None, verb: str, entity: str, entity_id: str, why: str,
          detail: dict[str, Any] | None = None, at: datetime | None = None) -> None:
    """Queue a row; it is chained and written when the transaction commits, and dropped if it rolls back."""
    rid = request_id_var.get()
    row = AuditLog(at=at or get_clock().now(), user_id=user_id, role=role or "system", verb=verb, entity=entity,
                   entity_id=entity_id, why=why[:120], request_id=None if rid == "-" else rid,
                   detail=detail or {})
    if not db.in_transaction():
        db.begin()  # so that a rollback has something to end
    db.info.setdefault(_PENDING, []).append(row)


@event.listens_for(Session, "before_commit")
def _write_chain(db: Session) -> None:
    """One lock and one head update per transaction, taken as late as possible."""
    if db.in_nested_transaction():
        return
    rows: list[AuditLog] = db.info.pop(_PENDING, [])
    if not rows:
        return
    head = _head(db)
    prev = head.hash
    for row in rows:
        row.prev_hash = prev
        row.detail_hash = detail_digest(row.detail)
        row.hash = prev = row_hash(prev, row)
        db.add(row)
    head.hash = prev


@event.listens_for(Session, "after_transaction_end")
def _discard(db: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        db.info.pop(_PENDING, None)


def verify(db: Session, since: datetime | None = None, until: datetime | None = None) -> dict[str, Any]:
    """Recompute the chain. The first row checked is trusted for its predecessor's hash."""
    q = select(AuditLog).order_by(AuditLog.id)
    if since:
        q = q.where(AuditLog.at >= since)
    if until:
        q = q.where(AuditLog.at <= until)
    checked, prev, bad = 0, None, None
    for row in db.scalars(q.execution_options(yield_per=500)):
        checked += 1
        expected_prev = row.prev_hash if prev is None else prev
        detail_ok = row.detail == PURGED or row.detail_hash == detail_digest(row.detail)
        if row.prev_hash != expected_prev or row.hash != row_hash(expected_prev, row) or not detail_ok:
            bad = row.id
            break
        prev = row.hash
    truncated = False
    if bad is None and since is None and until is None:
        head = db.get(AuditHead, 1)
        truncated = head is not None and head.hash != (prev or GENESIS)  # newest rows removed
    return {"valid": bad is None and not truncated, "checked": checked, "first_bad_id": bad, "truncated": truncated}

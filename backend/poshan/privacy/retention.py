"""Retention job: blank assistant log detail after 90 days, purge sync receipts and old audit rows.

Dry-run by default (`python -m poshan.privacy.retention [--apply]`). Periods are proposals for legal review.
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from typing import Any

from sqlalchemy import String, cast, delete, func, select, update
from sqlalchemy.orm import Session

from poshan.core.audit import PURGED
from poshan.core.clock import get_clock
from poshan.core.models import AuditLog, SyncLog

ASSISTANT_LOG_DAYS = 90
SYNC_LOG_DAYS = 90
AUDIT_DAYS = 365 * 3


def run(db: Session, apply: bool = False) -> dict[str, Any]:
    """Assistant rows keep their place in the audit chain and lose their detail; audit rows past policy are
    removed from the oldest end only, so the remaining chain still verifies."""
    now = get_clock().now()
    assistant = [AuditLog.entity == "assistant", AuditLog.at < now - timedelta(days=ASSISTANT_LOG_DAYS),
                 cast(AuditLog.detail, String) != json.dumps(PURGED)]
    sync = [SyncLog.at < now - timedelta(days=SYNC_LOG_DAYS)]
    first_kept = db.scalar(select(func.min(AuditLog.id)).where(AuditLog.at >= now - timedelta(days=AUDIT_DAYS)))
    if first_kept is None:
        first_kept = db.scalar(select(func.max(AuditLog.id))) or 0  # never empty the table
    old = [AuditLog.id < first_kept]

    items = []
    for name, model, where, days in (("assistant_logs", AuditLog, assistant, ASSISTANT_LOG_DAYS),
                                     ("sync_receipts", SyncLog, sync, SYNC_LOG_DAYS),
                                     ("audit_rows", AuditLog, old, AUDIT_DAYS)):
        n = db.scalar(select(func.count()).select_from(model).where(*where)) or 0
        if apply and n:
            if name == "assistant_logs":
                db.execute(update(AuditLog).where(*where).values(detail=PURGED))
            else:
                db.execute(delete(model).where(*where))
        items.append({"what": name, "keep_days": days, "eligible": int(n), "purged": int(n) if apply else 0})
    return {"dry_run": not apply, "as_of": now.isoformat(timespec="seconds"), "items": items,
            "note": "Retention periods are proposals - for legal review."}


def main() -> None:
    from poshan.core.db import session_factory

    apply = "--apply" in sys.argv
    with session_factory()() as db:
        print(run(db, apply=apply))
        if apply:
            db.commit()


if __name__ == "__main__":
    main()

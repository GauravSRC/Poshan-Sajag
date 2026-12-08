"""Retention job: purge assistant logs > 90 days, sync receipts > 90 days, audit rows > policy.

Dry-run by default (`python -m poshan.privacy.retention [--apply]`). Periods are proposals for legal review.
"""

from __future__ import annotations

import sys
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from poshan.core.clock import get_clock
from poshan.core.models import AuditLog, SyncLog

ASSISTANT_LOG_DAYS = 90
SYNC_LOG_DAYS = 90
AUDIT_DAYS = 365 * 3


def run(db: Session, apply: bool = False) -> dict[str, Any]:
    now = get_clock().now()
    rules = [
        ("assistant_logs", AuditLog, [AuditLog.entity == "assistant",
                                      AuditLog.at < now - timedelta(days=ASSISTANT_LOG_DAYS)], ASSISTANT_LOG_DAYS),
        ("sync_receipts", SyncLog, [SyncLog.at < now - timedelta(days=SYNC_LOG_DAYS)], SYNC_LOG_DAYS),
        ("audit_rows", AuditLog, [AuditLog.entity != "assistant",
                                  AuditLog.at < now - timedelta(days=AUDIT_DAYS)], AUDIT_DAYS),
    ]
    items = []
    for name, model, where, days in rules:
        n = db.scalar(select(func.count()).select_from(model).where(*where)) or 0
        if apply and n:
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

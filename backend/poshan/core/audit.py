"""Audit trail: one row for every child read and every write (who, role, what, when, why)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from poshan.core.clock import get_clock
from poshan.core.logging import request_id_var
from poshan.core.models import AuditLog


def audit(db: Session, user_id: str, role: str | None, verb: str, entity: str, entity_id: str, why: str,
          detail: dict[str, Any] | None = None, at: datetime | None = None) -> None:
    rid = request_id_var.get()
    db.add(AuditLog(at=at or get_clock().now(), user_id=user_id, role=role or "system", verb=verb, entity=entity,
                    entity_id=entity_id, why=why[:120], request_id=None if rid == "-" else rid,
                    detail=detail or {}))

"""Admin / judge: audit log viewer, feature flags (AI kill switch) and demo reset."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.api.routers.auth import require_demo
from poshan.api.security import CurrentUser, Principal, require
from poshan.core import flags
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.db import get_db, reset_engine
from poshan.core.models import AuditLog, Consent
from poshan.core.schemas import ConsentIn, FlagsIn
from poshan.privacy import retention

router = APIRouter(tags=["admin"])
DB = Annotated[Session, Depends(get_db)]


@router.get("/audit")
def audit_log(db: DB, user: Principal = require("admin", "cdpo"), limit: int = 100, entity: str | None = None,
              user_id: str | None = None, verb: str | None = None) -> dict[str, Any]:
    """Who read or changed what, when and why (newest first)."""
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(max(1, min(limit, 500)))
    if entity:
        q = q.where(AuditLog.entity == entity)
    if user_id:
        q = q.where(AuditLog.user_id == user_id)
    if verb:
        q = q.where(AuditLog.verb == verb)
    rows = list(db.scalars(q))
    audit(db, user.id, user.role, "read", "audit_log", entity or "*", "audit review", {"n": len(rows)})
    db.commit()
    return {"rows": [{"id": r.id, "at": r.at.isoformat(timespec="seconds"), "user_id": r.user_id, "role": r.role,
                      "verb": r.verb, "entity": r.entity, "entity_id": r.entity_id, "why": r.why,
                      "request_id": r.request_id, "detail": r.detail} for r in rows]}


def _flags_view(db: Session) -> dict[str, Any]:
    values = flags.get_all(db)
    return {"flags": [{"key": k, "value": values[k], **meta} for k, meta in flags.FLAGS.items()]}


@router.get("/flags")
def get_flags(user: CurrentUser, db: DB) -> dict[str, Any]:
    """Current kill-switch state (every role: the apps show a banner when AI is off)."""
    out = _flags_view(db)
    db.rollback()
    return out


@router.get("/admin/flags")
def admin_flags(db: DB, user: Principal = require("admin")) -> dict[str, Any]:
    out = _flags_view(db)
    db.rollback()
    return out


@router.put("/admin/flags")
def put_flags(body: FlagsIn, db: DB, user: Principal = require("admin")) -> dict[str, Any]:
    """Switch AI ranking / the LLM assistant on or off; applies live to every request."""
    now = get_clock().now()
    for k, v in body.model_dump(exclude_none=True).items():
        flags.set_flag(db, k, bool(v), user.id, now)
        audit(db, user.id, user.role, "update", "flag", k, "kill switch", {"value": v})
    db.flush()
    out = _flags_view(db)
    db.commit()
    return out


@router.post("/admin/demo-reset")
def demo_reset(user: Principal = require("admin")) -> dict[str, Any]:
    """Re-seed the demo database from the committed artifacts (all changes are discarded)."""
    from poshan.core.db import session_factory
    from poshan.core.seed import ensure_seeded, seeded_at
    from poshan.providers import chaos

    require_demo()
    chaos.reset()
    reset_engine()
    ensure_seeded(force=True)
    with session_factory()() as db:
        audit(db, user.id, user.role, "reset", "demo", "all", "demo reset")
        db.commit()
        return {"reset": True, "seeded_at": seeded_at(db)}


NOTICE_VERSION = "2026-12-v1"


@router.post("/consent")
def accept_notice(body: ConsentIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Record that this user accepted the in-app notice (versioned)."""
    now = get_clock().now()
    db.add(Consent(user_id=user.id, notice_version=body.notice_version, accepted_at=now))
    audit(db, user.id, user.role, "create", "consent", user.id, "notice accepted", {"version": body.notice_version})
    db.commit()
    return {"recorded": True, "notice_version": body.notice_version, "current": body.notice_version == NOTICE_VERSION}


@router.get("/privacy/retention")
def retention_report(db: DB, user: Principal = require("admin", "cdpo")) -> dict[str, Any]:
    """Dry run: what the retention job would purge."""
    out = retention.run(db, apply=False)
    db.rollback()
    return out

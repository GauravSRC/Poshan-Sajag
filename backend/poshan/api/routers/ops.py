"""Operations and transparency: system status, provider health, demo failure switches, audit-chain check and
the record of who opened a child's file."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan import __version__
from poshan.api.security import CurrentUser, Principal, get_child_scoped, require
from poshan.core import audit as audit_log
from poshan.core import flags
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.config import get_settings
from poshan.core.db import get_db
from poshan.core.models import AuditLog
from poshan.providers import chaos, registry
from poshan.risk.model import get_model
from poshan.voice import service as voice

router = APIRouter(tags=["ops"])
DB = Annotated[Session, Depends(get_db)]


def _configured() -> dict[tuple[str, str], bool]:
    from poshan.assistant.llm import get_provider

    out: dict[tuple[str, str], bool] = {}
    for kind, factory in (("asr", voice.asr_provider), ("tts", voice.tts_provider)):
        for k, name in registry.SPECS:
            if k == kind:
                p = factory(name)
                out[(kind, name)] = bool(p and p.available())
    llm = get_provider()
    out[("llm", llm.name)] = llm.name != "none" and llm.available()
    return out


@router.get("/providers/status")
def providers(user: CurrentUser) -> dict[str, Any]:
    """Configured, verified-against-docs, circuit state, last latency and estimated spend per provider."""
    return {"providers": registry.status(_configured()), "voice_order": get_settings().voice_order,
            "daily_budget_inr": get_settings().provider_daily_budget_inr}


@router.get("/status")
def status(user: CurrentUser, db: DB) -> dict[str, Any]:
    s = get_settings()
    out = {
        "version": __version__,
        "git_sha": (os.environ.get("RENDER_GIT_COMMIT") or os.environ.get("GIT_SHA") or "")[:12] or None,
        "model_version": get_model().version,
        "app_env": s.app_env,
        "demo_mode": s.demo_mode,
        "demo_today": get_clock().today().isoformat(),
        "flags": flags.get_all(db),
        "chaos": chaos.state() if chaos.enabled() else None,
        "providers": registry.status(_configured()),
    }
    db.rollback()
    return out


def _require_chaos() -> None:
    if not chaos.enabled():
        raise HTTPException(404, detail="not found")


def _chaos_view() -> dict[str, Any]:
    return {"toggles": [{"key": k, "value": v, **chaos.TOGGLES[k]} for k, v in chaos.state().items()]}


@router.get("/admin/chaos")
def get_chaos(user: Principal = require("admin")) -> dict[str, Any]:
    _require_chaos()
    return _chaos_view()


class ChaosIn(BaseModel):
    key: str
    value: bool


@router.put("/admin/chaos")
def put_chaos(body: ChaosIn, db: DB, user: Principal = require("admin")) -> dict[str, Any]:
    _require_chaos()
    if body.key not in chaos.TOGGLES:
        raise HTTPException(422, detail="unknown switch")
    chaos.set_toggle(body.key, body.value)
    audit(db, user.id, user.role, "update", "chaos", body.key, "demo failure switch", {"value": body.value})
    db.commit()
    return _chaos_view()


@router.get("/audit/verify")
def verify_chain(db: DB, user: Principal = require("admin", "cdpo"), since: datetime | None = None,
                 until: datetime | None = None) -> dict[str, Any]:
    """Recompute the audit hash chain and report the first broken row, if any."""
    out = audit_log.verify(db, since, until)
    db.rollback()
    return out


@router.get("/children/{child_id}/access")
def who_viewed(child_id: str, db: DB, user: Principal = require("supervisor", "cdpo"),
               limit: int = 50) -> dict[str, Any]:
    """Who opened this child's record, when and why (within the caller's scope)."""
    get_child_scoped(db, user, child_id)
    rows = list(db.scalars(select(AuditLog).where(AuditLog.entity == "child", AuditLog.entity_id == child_id,
                                                  AuditLog.verb == "read")
                           .order_by(AuditLog.id.desc()).limit(max(1, min(limit, 200)))))
    out = [{"at": r.at.isoformat(timespec="seconds"), "user_id": r.user_id, "role": r.role, "why": r.why}
           for r in rows]
    audit(db, user.id, user.role, "read", "access_log", child_id, "who viewed this child", {"n": len(out)})
    db.commit()
    return {"child_id": child_id, "views": out}

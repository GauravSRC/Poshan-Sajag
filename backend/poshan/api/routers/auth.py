"""Demo login (role picker + PIN) and the current user."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.api.security import CurrentUser, allowed_awcs, issue_token, verify_pin
from poshan.core import ratelimit
from poshan.core.audit import audit
from poshan.core.config import get_settings
from poshan.core.db import get_db
from poshan.core.models import AWC, User
from poshan.core.schemas import DemoLogin

router = APIRouter(tags=["auth"])


def require_demo() -> None:
    """Demo accounts do not exist outside demo mode (production needs state SSO or OTP)."""
    s = get_settings()
    if s.is_production or not s.demo_mode:
        raise HTTPException(404, detail="not found")

ROLE_LABELS = {"aww": ("आंगनवाड़ी कार्यकर्ता", "Anganwadi worker"), "supervisor": ("मुख्य सेविका", "Mukhya Sevika"),
               "cdpo": ("CDPO", "Block officer (CDPO)"), "anm": ("ANM", "ANM (health)"),
               "admin": ("निर्णायक / एडमिन", "Judge / admin")}


def _user_view(u: User, awcs: list[str] | None = None) -> dict[str, Any]:
    hi, en = ROLE_LABELS[u.role]
    out: dict[str, Any] = {"id": u.id, "name": u.name, "name_hi": u.name_hi, "role": u.role, "role_hi": hi, "role_en": en,
           "awc": u.awc, "sector": u.sector, "block": u.block}
    if awcs is not None:
        out["awcs"] = awcs
    return out


@router.get("/auth/demo-users")
def demo_users(db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    """Seeded demo accounts for the role picker (all PIN 1234). Featured accounts first."""
    require_demo()
    users = list(db.scalars(select(User).order_by(User.featured.desc(), User.role, User.id)))
    villages = {a.id: (a.village, a.village_hi) for a in db.scalars(select(AWC))}
    out = []
    for u in users:
        v = _user_view(u)
        v["featured"] = u.featured
        if u.awc:
            v["village"], v["village_hi"] = villages[u.awc]
        out.append(v)
    db.rollback()
    return {"banner": {"hi": "डेमो वातावरण · काल्पनिक (सिंथेटिक) डेटा", "en": "Demo environment · synthetic data"},
            "pin_hint": "1234", "users": out}


@router.post("/auth/demo-login")
def demo_login(body: DemoLogin, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    require_demo()
    ratelimit.check_lock(body.user_id)
    u = db.get(User, body.user_id)
    if u is None or not verify_pin(u, body.pin):
        ratelimit.pin_failed(body.user_id)
        raise HTTPException(status_code=401, detail="wrong user or PIN")
    ratelimit.pin_succeeded(body.user_id)
    token, ttl = issue_token(u)
    audit(db, u.id, u.role, "login", "user", u.id, "demo login")
    db.commit()
    return {"access_token": token, "token_type": "bearer", "expires_in": ttl, "user": _user_view(u)}


@router.get("/me")
def me(user: CurrentUser, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    u = db.get(User, user.id)
    assert u is not None
    out = _user_view(u, allowed_awcs(db, user))
    db.rollback()
    return out

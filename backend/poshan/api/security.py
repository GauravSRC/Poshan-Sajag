"""Demo authentication (role picker + PIN -> JWT) and role-based access control.

RBAC is enforced in queries: every child, list, dashboard and queue is filtered to the caller's
scope (AWW: own centre; Mukhya Sevika / ANM: own sector; CDPO: the block). Admin / judge accounts see
evidence, flags and the audit log but no child records.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.core.config import get_settings
from poshan.core.db import get_db
from poshan.core.models import AWC, Child, User
from poshan.core.seed import pin_hash

ALGORITHM = "HS256"
ROLES = ("aww", "supervisor", "cdpo", "anm", "admin")
CHILD_READERS = ("aww", "supervisor", "cdpo", "anm")


@dataclass(frozen=True)
class Principal:
    id: str
    role: str
    name: str
    name_hi: str
    awc: str | None
    sector: str | None
    block: str

    @property
    def is_supervisory(self) -> bool:
        return self.role in ("supervisor", "cdpo")


def issue_token(u: User) -> tuple[str, int]:
    s = get_settings()
    ttl = s.jwt_ttl_hours * 3600
    # expiry is real time (not the demo clock), so tokens behave normally on any calendar day
    import time as _t

    now = int(_t.time())
    payload = {"sub": u.id, "role": u.role, "awc": u.awc, "sector": u.sector, "iat": now, "exp": now + ttl}
    return jwt.encode(payload, s.jwt_secret, algorithm=ALGORITHM), ttl


def verify_pin(u: User, pin: str) -> bool:
    return hmac.compare_digest(u.pin_hash, pin_hash(u.id, pin))


def _unauthorized(msg: str = "not authenticated") -> HTTPException:
    return HTTPException(status_code=401, detail=msg, headers={"WWW-Authenticate": "Bearer"})


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> Principal:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise _unauthorized()
    try:
        payload = jwt.decode(auth[7:], get_settings().jwt_secret, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError as e:
        raise _unauthorized("token expired") from e
    except jwt.PyJWTError as e:
        raise _unauthorized("invalid token") from e
    u = db.get(User, str(payload.get("sub")))
    principal = None if u is None else Principal(u.id, u.role, u.name, u.name_hi, u.awc, u.sector, u.block)
    # End the read transaction now: the request may wait for a handler thread next, and must not hold a
    # pooled connection while it waits.
    db.rollback()
    if principal is None or principal.role != payload.get("role"):
        raise _unauthorized("unknown user")
    return principal


CurrentUser = Annotated[Principal, Depends(current_user)]


def require(*roles: str):  # type: ignore[no-untyped-def]
    def dep(user: CurrentUser) -> Principal:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail=f"role {user.role} may not do this")
        return user

    return Depends(dep)


def allowed_awcs(db: Session, user: Principal) -> list[str]:
    """Centres whose children this user may see (empty for admin)."""
    if user.role == "aww":
        return [user.awc] if user.awc else []
    if user.role in ("supervisor", "anm"):
        return list(db.scalars(select(AWC.id).where(AWC.sector == user.sector).order_by(AWC.id)))
    if user.role == "cdpo":
        return list(db.scalars(select(AWC.id).where(AWC.block == user.block).order_by(AWC.id)))
    return []


def check_awc(db: Session, user: Principal, awc: str) -> None:
    if db.get(AWC, awc) is None:
        raise HTTPException(status_code=404, detail="centre not found")
    if awc not in allowed_awcs(db, user):
        raise HTTPException(status_code=403, detail="centre outside your scope")


def get_child_scoped(db: Session, user: Principal, child_id: str) -> Child:
    if user.role not in CHILD_READERS:
        raise HTTPException(status_code=403, detail="this role cannot open child records")
    # scope is part of the query: a child outside the caller's centres is never loaded
    c = db.scalars(select(Child).where(Child.id == child_id, Child.awc.in_(allowed_awcs(db, user)))).first()
    if c is not None and c.merged_into:
        raise HTTPException(status_code=404, detail=f"record merged into {c.merged_into}")
    if c is None:
        if db.get(Child, child_id) is not None:
            raise HTTPException(status_code=403, detail="child outside your scope")
        raise HTTPException(status_code=404, detail="child not found")
    return c

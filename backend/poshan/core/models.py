"""Database tables. Datetimes are naive IST (see core/clock.py)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from poshan.core.db import Base


class Meta(Base):
    __tablename__ = "meta"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class AWC(Base):
    __tablename__ = "awcs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    num: Mapped[int] = mapped_column(Integer)
    sector: Mapped[str] = mapped_column(String(16), index=True)
    block: Mapped[str] = mapped_column(String(16))
    village: Mapped[str] = mapped_column(String(64))
    village_hi: Mapped[str] = mapped_column(String(64))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    capacity: Mapped[int] = mapped_column(Integer, default=5)
    gm_day: Mapped[int] = mapped_column(Integer)
    thr_day: Mapped[int] = mapped_column(Integer)
    dq: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    name_hi: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), index=True)   # aww | supervisor | cdpo | anm | admin
    awc: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(16), nullable=True)
    block: Mapped[str] = mapped_column(String(16))
    pin_hash: Mapped[str] = mapped_column(String(128))
    featured: Mapped[bool] = mapped_column(Boolean, default=False)  # shown first in the demo role picker


class Child(Base):
    __tablename__ = "children"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    awc: Mapped[str] = mapped_column(String(16), ForeignKey("awcs.id"), index=True)
    sex: Mapped[str] = mapped_column(String(1))
    dob: Mapped[date] = mapped_column(Date)
    identity_enc: Mapped[str] = mapped_column(Text)              # Fernet token of names + phone hash
    audit_social_group: Mapped[str | None] = mapped_column(String(16), nullable=True)  # fairness audit only
    lbw: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    birth_weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    household: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    sources: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    thr: Mapped[list[Any]] = mapped_column(JSON, default=list)
    illness: Mapped[list[Any]] = mapped_column(JSON, default=list)
    vaccines: Mapped[list[Any]] = mapped_column(JSON, default=list)
    hcm: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    events: Mapped[list[Any]] = mapped_column(JSON, default=list)
    data_version: Mapped[int] = mapped_column(Integer, default=1)
    merged_into: Mapped[str | None] = mapped_column(String(16), nullable=True)  # set by a linkage "same" decision


class MeasurementRow(Base):
    __tablename__ = "measurements"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    child_id: Mapped[str] = mapped_column(String(16), ForeignKey("children.id"), index=True)
    client_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    on: Mapped[date] = mapped_column(Date)
    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Float, nullable=True)
    muac_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    oedema: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(8), default="ok")
    codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    superseded_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    corrects: Mapped[str | None] = mapped_column(String(24), nullable=True)
    height_carried: Mapped[bool] = mapped_column(Boolean, default=False)
    z: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="seed")   # seed | app | voice
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def as_record(self) -> dict[str, Any]:
        return {"mid": self.id, "on": self.on.isoformat(), "w": self.weight_kg, "h": self.height_cm,
                "muac": self.muac_mm, "oedema": self.oedema, "status": self.status, "codes": self.codes or [],
                "confirmed": self.confirmed, "sup": self.superseded_on.isoformat() if self.superseded_on else None,
                "z": self.z}


class Action(Base):
    __tablename__ = "actions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    child_id: Mapped[str] = mapped_column(String(16), ForeignKey("children.id"), index=True)
    awc: Mapped[str] = mapped_column(String(16), index=True)
    rule_id: Mapped[str] = mapped_column(String(24))
    trigger_key: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | done | superseded | closed
    due: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    misses: Mapped[int] = mapped_column(Integer, default=0)
    last_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_driven: Mapped[bool] = mapped_column(Boolean, default=False)
    risk: Mapped[float | None] = mapped_column(Float, nullable=True)   # calibrated risk when created
    tier: Mapped[str] = mapped_column(String(12))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    queued: Mapped[list[str]] = mapped_column(JSON, default=list)       # other applicable rules ("next")
    history: Mapped[list[Any]] = mapped_column(JSON, default=list)      # [{at, event, by, reason}]
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # follow-up of this action

    __table_args__ = (Index("ix_actions_awc_status", "awc", "status"),)


class Escalation(Base):
    __tablename__ = "escalations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    child_id: Mapped[str] = mapped_column(String(16), ForeignKey("children.id"), index=True)
    awc: Mapped[str] = mapped_column(String(16), index=True)
    sector: Mapped[str] = mapped_column(String(16), index=True)
    action_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(24))        # MISSED_TWICE | MAM_NO_GAIN | SAM_REFERRAL_48H
    to_roles: Mapped[list[str]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | ack | resolved
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ack_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ack_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class Handoff(Base):
    """ANM/health hand-off. `ekavach_stub` shows the record that would be posted to eKavach."""

    __tablename__ = "handoffs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    child_id: Mapped[str] = mapped_column(String(16), ForeignKey("children.id"), index=True)
    awc: Mapped[str] = mapped_column(String(16), index=True)
    sector: Mapped[str] = mapped_column(String(16), index=True)
    action_id: Mapped[int] = mapped_column(Integer, unique=True)
    kind: Mapped[str] = mapped_column(String(24))       # nrc_referral | appetite_test | medical_check | cmam
    status: Mapped[str] = mapped_column(String(12), default="sent")  # sent | completed | closed
    created_at: Mapped[datetime] = mapped_column(DateTime)
    ekavach_stub: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    role: Mapped[str] = mapped_column(String(16))
    verb: Mapped[str] = mapped_column(String(32))        # read | create | update | ...
    entity: Mapped[str] = mapped_column(String(24))
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    why: Mapped[str] = mapped_column(String(120))
    request_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    detail_hash: Mapped[str] = mapped_column(String(64), default="")
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    hash: Mapped[str] = mapped_column(String(64), default="")


class AuditHead(Base):
    """The newest hash of the audit chain (one row)."""

    __tablename__ = "audit_head"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)
    hash: Mapped[str] = mapped_column(String(64))


class Flag(Base):
    __tablename__ = "flags"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class LinkReview(Base):
    __tablename__ = "link_reviews"
    card_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    awc: Mapped[str] = mapped_column(String(16), index=True)
    card: Mapped[dict[str, Any]] = mapped_column(JSON)
    decision: Mapped[str | None] = mapped_column(String(12), nullable=True)   # same | different | skip
    decided_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SyncLog(Base):
    """Idempotency record for offline mutations replayed through /sync."""

    __tablename__ = "sync_log"
    client_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(24))
    at: Mapped[datetime] = mapped_column(DateTime)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)


class Consent(Base):
    """Versioned acceptance of the in-app notice by a user (worker / supervisor)."""

    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    notice_version: Mapped[str] = mapped_column(String(16))
    accepted_at: Mapped[datetime] = mapped_column(DateTime)


class ImportRow(Base):
    """Staged integration rows, keyed by their natural key (idempotent re-import)."""

    __tablename__ = "import_rows"
    source: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class RationLedger(Base):
    """Monthly take-home ration stock per centre (synthetic; face verification comes from Poshan Tracker)."""

    __tablename__ = "ration_ledger"
    awc: Mapped[str] = mapped_column(String(16), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    received: Mapped[int] = mapped_column(Integer)
    issued: Mapped[int] = mapped_column(Integer)
    face_verified: Mapped[int] = mapped_column(Integer)


class IntegrityReview(Base):
    """Append-only: supervisor decisions and worker explanations on an integrity flag."""

    __tablename__ = "integrity_reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flag_key: Mapped[str] = mapped_column(String(48), index=True)
    awc: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    by: Mapped[str] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime)


class SpotCheck(Base):
    """A supervisor's own re-measurement, kept beside the worker's value."""

    __tablename__ = "spot_checks"
    child_id: Mapped[str] = mapped_column(String(16), ForeignKey("children.id"), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    awc: Mapped[str] = mapped_column(String(16), index=True)
    supervisor_kg: Mapped[float] = mapped_column(Float)
    worker_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    by: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(DateTime)


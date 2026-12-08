"""ASSUMED source schemas - pending official data dictionaries. Do not treat as the real export formats."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Row(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PoshanTrackerGrowth(_Row):
    pt_id: str = Field(min_length=3, max_length=32)
    awc_code: str = Field(min_length=1, max_length=16)
    measured_on: dt.date
    weight_kg: float = Field(gt=0.5, lt=40)
    height_cm: float | None = Field(default=None, gt=30, lt=140)
    muac_mm: float | None = Field(default=None, gt=60, lt=250)
    oedema: bool = False


class FrsDistribution(_Row):
    frs_id: str = Field(min_length=3, max_length=32)
    awc_code: str = Field(min_length=1, max_length=16)
    event_date: dt.date
    kind: Literal["thr", "hcm"]
    received: bool


class EkavachHealth(_Row):
    ekavach_id: str = Field(min_length=3, max_length=32)
    event_date: dt.date
    kind: Literal["illness", "referral"]
    code: str = Field(min_length=1, max_length=40)


class UwinImmunisation(_Row):
    uwin_id: str = Field(min_length=3, max_length=32)
    vaccine: str = Field(min_length=1, max_length=20)
    due_on: dt.date
    given_on: dt.date | None = None


class FamilyIdHousehold(_Row):
    fid_id: str = Field(min_length=3, max_length=32)
    household_id: str = Field(min_length=3, max_length=32)
    size: int = Field(ge=1, le=40)
    sex: Literal["M", "F"]
    dob: dt.date

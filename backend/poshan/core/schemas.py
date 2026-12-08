"""Request bodies (Pydantic v2). Responses are plain JSON documented in the routers."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class DemoLogin(BaseModel):
    user_id: str = Field(max_length=32)
    pin: str = Field(min_length=4, max_length=8)


class MeasurementIn(BaseModel):
    client_id: str | None = Field(default=None, max_length=64, description="Idempotency key from the device")
    date: dt.date | None = None
    weight_kg: float | None = Field(default=None, gt=0, lt=200)
    height_cm: float | None = Field(default=None, gt=0, lt=200)
    muac_mm: float | None = Field(default=None, gt=0, lt=400)
    oedema: bool = False
    source: Literal["app", "voice", "keypad"] = "app"

    @model_validator(mode="after")
    def _something(self) -> MeasurementIn:
        if self.weight_kg is None and self.height_cm is None and self.muac_mm is None and not self.oedema:
            raise ValueError("at least one of weight_kg, height_cm, muac_mm or oedema is required")
        return self


class CorrectionIn(BaseModel):
    client_id: str | None = Field(default=None, max_length=64)
    weight_kg: float | None = Field(default=None, gt=0, lt=200)
    height_cm: float | None = Field(default=None, gt=0, lt=200)
    muac_mm: float | None = Field(default=None, gt=0, lt=400)
    oedema: bool = False
    source: Literal["app", "voice", "keypad"] = "app"


class ActionComplete(BaseModel):
    status: Literal["done", "not_done"] = "done"
    reason: Literal["away", "sick", "refused", "other"] | None = None
    note: str | None = Field(default=None, max_length=280)
    outcome: dict[str, Any] | None = None
    client_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _reason(self) -> ActionComplete:
        if self.status == "not_done" and self.reason is None:
            raise ValueError("a reason is required when the action could not be done")
        return self


class SyncMutation(BaseModel):
    client_id: str = Field(max_length=64)
    kind: Literal["measurement", "confirm", "correct", "action"]
    child_id: str | None = None
    measurement_id: str | None = None
    action_id: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class SyncIn(BaseModel):
    mutations: list[SyncMutation] = Field(default_factory=list, max_length=200)


class EscalationUpdate(BaseModel):
    note: str | None = Field(default=None, max_length=280)


class CapacityIn(BaseModel):
    capacity: int = Field(ge=1, le=15)


class LinkDecision(BaseModel):
    decision: Literal["same", "different", "skip"]


class FlagsIn(BaseModel):
    ai_ranking: bool | None = None
    llm_assistant: bool | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    kind: Literal["why", "what", "free"] = "free"
    child_id: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=500)


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=400)


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    field: Literal["weight", "height", "muac"] | None = None


class ConsentIn(BaseModel):
    notice_version: str = Field(min_length=1, max_length=16)

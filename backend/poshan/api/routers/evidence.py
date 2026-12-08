"""Model evidence served from committed artifacts (public: no personal data)."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException

from poshan.core.config import get_settings

router = APIRouter(tags=["evidence"])


@lru_cache(maxsize=16)
def _evidence(name: str) -> dict[str, Any]:
    path = get_settings().artifacts_dir / "evidence" / f"{name}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{name} not built")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@router.get("/model/card")
def model_card() -> dict[str, Any]:
    return _evidence("model_card")


@router.get("/model/fairness")
def fairness() -> dict[str, Any]:
    return _evidence("fairness")


@router.get("/model/drift")
def drift() -> dict[str, Any]:
    return _evidence("drift")


@router.get("/model/eval")
def model_eval() -> dict[str, Any]:
    return _evidence("model_eval")


@router.get("/impact/backtest")
def backtest() -> dict[str, Any]:
    return _evidence("backtest")


@router.get("/dq/summary")
def dq_summary() -> dict[str, Any]:
    return _evidence("dq")


@router.get("/linkage/summary")
def linkage_summary() -> dict[str, Any]:
    return _evidence("linkage")


@router.get("/assistant/guardrails")
def guardrails() -> dict[str, Any]:
    """Assistant guardrail eval (eval_set.yaml) with template, grounded, adversarial and failing mock LLMs."""
    return _evidence("guardrails")

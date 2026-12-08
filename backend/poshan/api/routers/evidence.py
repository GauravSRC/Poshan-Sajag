"""Model evidence served from committed artifacts (public: no personal data)."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from poshan.core.config import get_settings
from poshan.impact import costs, simulate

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


@router.get("/impact/simulate")
def impact_simulate(k: int = Query(5, ge=1, le=10), effect: float = Query(0.20, ge=0, le=0.40),
                    completion: float = Query(0.8, ge=0, le=1),
                    incidence: float | None = Query(None, gt=0, le=2000)) -> dict[str, Any]:
    """Projected onsets averted per 1,000 children per year under stated assumptions."""
    return simulate.simulate(_evidence("backtest"), k=k, effect=effect, completion=completion, incidence=incidence)


@router.get("/costs/estimate")
def costs_estimate(questions_per_day: float = Query(5, ge=0, le=200), asr_seconds_per_day: float = Query(60, ge=0, le=3600),
                   awcs_hosted: int = Query(5000, ge=1, le=200000)) -> dict[str, Any]:
    """Per-AWC monthly cost from placeholder unit prices."""
    return costs.estimate(costs.Prices(awcs_hosted=awcs_hosted),
                          costs.Usage(questions_per_day=questions_per_day, asr_seconds_per_day=asr_seconds_per_day))


def _loadtest() -> dict[str, Any] | None:
    path = get_settings().artifacts_dir / "evidence" / "loadtest.json"
    data: dict[str, Any] | None = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    return data


@router.get("/evidence")
def evidence_bundle() -> dict[str, Any]:
    """One bundle for all six judging criteria, built from the committed artifacts."""
    ev, link, dq = _evidence("model_eval"), _evidence("linkage"), _evidence("dq")
    back, fair, guard = _evidence("backtest"), _evidence("fairness"), _evidence("guardrails")
    card = _evidence("model_card")
    return {
        "synthetic": True,
        "model_version": ev["model_version"],
        "criteria": {
            "problem_understanding": {"dq": dq},
            "innovation": {"linkage": link},
            "technical": {"snapshot_metrics": ev["snapshot_metrics"], "event_metrics": ev["event_metrics"],
                          "monotonicity": ev["monotonicity"], "splits": ev["splits"]},
            "impact": {"backtest": back},
            "scalability": {"costs": costs.estimate(), "loadtest": _loadtest()},
            "responsible_ai": {"fairness": fair, "guardrails": guard, "limitations": card["limitations"],
                               "safety": card["safety"]},
        },
    }

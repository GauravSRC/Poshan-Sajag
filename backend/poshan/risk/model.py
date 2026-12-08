"""Layer 2 at runtime: the 60-day forecaster loaded from committed artifacts.

Only LightGBM and numpy are needed. Scores are calibrated with the persisted breakpoints; per-feature
contributions (log-odds, SHAP values for trees) come from `predict(pred_contrib=True)`.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from poshan.core.config import get_settings
from poshan.risk import calibrate


@dataclass(frozen=True)
class Score:
    raw: float                      # uncalibrated model probability
    p: float                        # calibrated 60-day probability
    contrib: dict[str, float]       # per-feature log-odds contributions
    bias: float


class RiskModel:
    def __init__(self, model_dir: Path) -> None:
        from poshan.core.lean import import_lightgbm

        lgb = import_lightgbm()
        self.meta: dict[str, Any] = json.loads((model_dir / "meta.json").read_text(encoding="utf-8"))
        self.features: list[str] = list(self.meta["features"])
        self.calibration: dict[str, Any] = self.meta["calibration"]
        self.thresholds: dict[str, float] = self.meta["thresholds"]
        self.version: str = self.meta["version"]
        self._booster = lgb.Booster(model_file=str(model_dir / "lgbm.txt"))
        self._lock = threading.Lock()
        if self._booster.feature_name() != self.features:
            raise ValueError("model feature order does not match meta.json")

    def matrix(self, rows: list[dict[str, float]]) -> np.ndarray:
        return np.array([[_num(r.get(f)) for f in self.features] for r in rows], dtype=float)

    def predict(self, X: np.ndarray) -> np.ndarray:
        with self._lock:
            raw = np.asarray(self._booster.predict(X))
        return calibrate.apply(self.calibration, raw)

    def score(self, features: dict[str, float]) -> Score:
        X = self.matrix([features])
        with self._lock:
            raw = float(np.asarray(self._booster.predict(X))[0])
            contrib = np.asarray(self._booster.predict(X, pred_contrib=True))[0]
        p = float(calibrate.apply(self.calibration, raw))
        return Score(raw=raw, p=p, contrib={f: float(c) for f, c in zip(self.features, contrib[:-1], strict=True)},
                     bias=float(contrib[-1]))

    def band(self, p: float) -> str:
        if p >= self.thresholds["rising"]:
            return "high"
        if p >= self.thresholds["watch"]:
            return "medium"
        return "low"


def _num(v: float | None) -> float:
    return math.nan if v is None else float(v)


@cache
def get_model() -> RiskModel:
    return RiskModel(get_settings().artifacts_dir / "model")

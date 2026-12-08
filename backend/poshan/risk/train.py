"""Train the 60-day forecaster (B2) and the growth-only baseline (B1). Pipeline-only.

B2: LightGBM, monotone constraints (lower WHZ, steeper decline, more missed THR, more recent illness
can never lower risk), class weighting, early stopping on an inner child-level holdout of the training
window, isotonic calibration on the out-of-time validation window (persisted as breakpoints).
B1: logistic regression on growth measurements only, calibrated the same way.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from poshan.core.config import get_settings
from poshan.features.snapshot import MODEL_FEATURES, MONOTONE
from poshan.risk import calibrate
from poshan.risk.dataset import HELD_OUT_AWCS, TRAIN_END, VAL_END, load_or_build, test_end

GROWTH_ONLY = ["whz", "waz", "haz", "muacz", "muac_mm", "whz_slope_60", "whz_slope_120", "wt_velocity_ratio", "months_flat",
               "age_months"]
SEED = 2026
PARAMS: dict[str, Any] = {
    "objective": "binary",
    "metric": "auc",
    "learning_rate": 0.04,
    "num_leaves": 7,
    "min_data_in_leaf": 20,
    "feature_fraction": 0.85,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 2.0,
    "monotone_constraints_method": "basic",
    "seed": SEED,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 1,
    "verbose": -1,
}


def model_version(today: date) -> str:
    return f"ps-risk-{today.strftime('%Y.%m')}-1"


def _child_folds(child_ids: pd.Series, k: int = 5) -> list[tuple[np.ndarray, np.ndarray]]:
    """Child-grouped folds (a child's snapshots never straddle train and test), stable across runs."""
    h = child_ids.map(lambda c: int(hashlib.sha256(c.encode()).hexdigest(), 16) % k).to_numpy()
    idx = np.arange(len(h))
    return [(idx[h != f], idx[h == f]) for f in range(k)]


def fit_isotonic(p: np.ndarray, y: np.ndarray) -> dict[str, list[float]]:
    return calibrate.fit(p, y)


def apply_iso(cal: dict[str, list[float]], p: np.ndarray) -> np.ndarray:
    return calibrate.apply(cal, p)


def train_b2(df: pd.DataFrame) -> tuple[Any, dict[str, list[float]], int]:
    import lightgbm as lgb

    tr = df[df["split"] == "train"]
    X, y = tr[MODEL_FEATURES].to_numpy(float), tr["label"].to_numpy(int)
    pos = y.mean()
    params = dict(PARAMS)
    params["monotone_constraints"] = [MONOTONE.get(f, 0) for f in MODEL_FEATURES]
    params["scale_pos_weight"] = float(np.sqrt((1 - pos) / pos))
    # number of rounds from child-grouped 5-fold CV on the training window (early stopping on AUC)
    cv = lgb.cv(params, lgb.Dataset(X, y, feature_name=MODEL_FEATURES, free_raw_data=False),
                num_boost_round=800, folds=_child_folds(tr["child_id"]), stratified=False,
                callbacks=[lgb.early_stopping(80, first_metric_only=True, verbose=False)])
    best = len(list(cv["valid auc-mean"]))  # type: ignore[arg-type]
    booster = lgb.train(params, lgb.Dataset(X, y, feature_name=MODEL_FEATURES), num_boost_round=best)
    va = df[df["split"] == "val"]
    cal = fit_isotonic(np.asarray(booster.predict(va[MODEL_FEATURES].to_numpy(float))), va["label"].to_numpy(int))
    return booster, cal, best


class GrowthOnlyLR:
    """B1 baseline: standardised logistic regression on growth features with median imputation."""

    def __init__(self) -> None:
        from sklearn.linear_model import LogisticRegression

        self.lr = LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0)
        self.med: np.ndarray | None = None
        self.mu: np.ndarray | None = None
        self.sd: np.ndarray | None = None

    def _prep(self, X: np.ndarray) -> np.ndarray:
        assert self.med is not None and self.mu is not None and self.sd is not None
        miss = np.isnan(X)
        Xf = np.where(miss, self.med, X)
        return np.hstack([(Xf - self.mu) / self.sd, miss.astype(float)])

    def fit(self, X: np.ndarray, y: np.ndarray) -> GrowthOnlyLR:
        self.med = np.nanmedian(X, axis=0)
        Xf = np.where(np.isnan(X), self.med, X)
        self.mu, self.sd = Xf.mean(axis=0), Xf.std(axis=0) + 1e-9
        self.lr.fit(self._prep(X), y)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        out: np.ndarray = self.lr.predict_proba(self._prep(X))[:, 1]
        return out


def train_b1(df: pd.DataFrame) -> tuple[GrowthOnlyLR, dict[str, list[float]]]:
    tr, va = df[df["split"] == "train"], df[df["split"] == "val"]
    m = GrowthOnlyLR().fit(tr[GROWTH_ONLY].to_numpy(float), tr["label"].to_numpy(int))
    cal = fit_isotonic(m.predict(va[GROWTH_ONLY].to_numpy(float)), va["label"].to_numpy(int))
    return m, cal


def choose_thresholds(p_cal: np.ndarray, y: np.ndarray) -> dict[str, float]:
    """Rising: the lowest cut whose flagged set still has precision >= 0.40 on validation (over 3x the
    base rate). Watch: risk above the validation base rate (above-average risk). Uncertainty band:
    +/-0.05 around the rising cut, used for the supervisor-review flag."""
    rise = float(np.quantile(p_cal, 0.95))
    for t in np.unique(np.round(p_cal, 3))[::-1]:
        sel = p_cal >= t
        if sel.sum() >= 20 and y[sel].mean() >= 0.40:
            rise = float(t)
    watch = min(float(y.mean()), rise - 0.05)
    return {"rising": round(rise, 3), "watch": round(watch, 3), "uncertainty_band": 0.05}


def run() -> dict[str, Any]:
    s = get_settings()
    df, _, _ = load_or_build()
    booster, cal, rounds = train_b2(df)
    b1, cal_b1 = train_b1(df)
    va = df[df["split"] == "val"]
    p_val = apply_iso(cal, booster.predict(va[MODEL_FEATURES].to_numpy(float)))
    thresholds = choose_thresholds(p_val, va["label"].to_numpy(int))
    out = s.artifacts_dir / "model"
    out.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(out / "lgbm.txt"))
    # LightGBM writes platform line endings; keep the committed artifact byte-identical across OSes
    model_txt = out / "lgbm.txt"
    model_txt.write_bytes(model_txt.read_bytes().replace(b"\r\n", b"\n"))
    meta = {
        "version": model_version(s.demo_today),
        "trained_on": "synthetic block (see docs/DATA.md)",
        "features": MODEL_FEATURES,
        "computed_not_input": ["month_sin", "month_cos"],
        "monotone": {f: MONOTONE.get(f, 0) for f in MODEL_FEATURES},
        "thresholds": thresholds,
        "calibration": cal,
        "boost_rounds": rounds,
        "params": {k: v for k, v in PARAMS.items() if k not in ("verbose",)},
        "splits": {"train_end": TRAIN_END.isoformat(), "val_end": VAL_END.isoformat(),
                   "test_end": test_end(s.demo_today).isoformat(), "held_out_awcs": HELD_OUT_AWCS},
        "n": {k: int(v) for k, v in df.groupby("split")["label"].count().items()},
        "positive_rate": {k: round(float(v), 4) for k, v in df.groupby("split")["label"].mean().dropna().items()},
        "horizon_days": 60,
        "excluded_from_inputs": ["sex", "social_group"],
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")
    # B1 is only needed for evaluation; keep it in the pipeline cache, not in shipped artifacts.
    import pickle

    from poshan.risk.dataset import cache_path

    cache_path("b1.pkl").write_bytes(pickle.dumps((b1, cal_b1)))
    print(json.dumps({"version": meta["version"], "rounds": rounds, "thresholds": thresholds, "n": meta["n"]}, indent=1))
    return meta


def main() -> None:
    # Run through the package module so pickled classes resolve to poshan.risk.train, not __main__.
    import importlib

    importlib.import_module("poshan.risk.train").run()


if __name__ == "__main__":
    main()

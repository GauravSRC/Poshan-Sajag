"""Export the forecaster for on-device scoring (pipeline-only).

Writes, for the offline app:
- frontend/src/lib/riskjs/model.json: trees as flat arrays, feature order, calibration breakpoints,
  cut-offs and version (from `booster.dump_model()`)
- frontend/src/lib/riskjs/fixtures.json: 1,000 snapshots with the Python probabilities, used by the
  TypeScript parity test (|delta p| < 1e-6)
- frontend/src/lib/rules/rules.json: an exact copy of the safety rules the API uses
- frontend/src/lib/growth/{dq_messages,fixtures}.json: see poshan/dq/export_js.py

A pure-Python evaluator over the exported arrays is checked against LightGBM before anything is
written, so the exported format is known to reproduce the booster.
"""

from __future__ import annotations

import json
import math
import shutil
from typing import Any

import numpy as np

from poshan.core.config import BACKEND_DIR, get_settings
from poshan.risk import calibrate
from poshan.risk.rules import RULES_PATH

FRONTEND_LIB = BACKEND_DIR.parent / "frontend" / "src" / "lib"
MISSING = {"None": 0, "Zero": 1, "NaN": 2}
N_FIXTURES = 1000
SEED = 2026


def flatten(tree: dict[str, Any]) -> dict[str, list[Any]]:
    """Internal nodes in pre-order; children >= 0 are node indices, < 0 are leaves (~index)."""
    f: list[int] = []
    t: list[float] = []
    d: list[int] = []
    m: list[int] = []
    left: list[int] = []
    right: list[int] = []
    leaves: list[float] = []

    def walk(node: dict[str, Any]) -> int:
        if "leaf_value" in node:
            leaves.append(float(node["leaf_value"]))
            return ~(len(leaves) - 1)
        if node.get("decision_type", "<=") != "<=":
            raise ValueError("only numerical <= splits are supported")
        i = len(f)
        f.append(int(node["split_feature"]))
        t.append(float(node["threshold"]))
        d.append(1 if node["default_left"] else 0)
        m.append(MISSING[node["missing_type"]])
        left.append(0)
        right.append(0)
        left[i] = walk(node["left_child"])
        right[i] = walk(node["right_child"])
        return i

    root = walk(tree["tree_structure"])
    return {"root": [root], "f": f, "t": t, "d": d, "m": m, "l": left, "r": right, "v": leaves}


def raw_score(model: dict[str, Any], x: list[float | None]) -> float:
    """Reference evaluator mirroring LightGBM's numerical decision (and the TypeScript port)."""
    total = 0.0
    for tr in model["trees"]:
        node = tr["root"][0]
        while node >= 0:
            v = x[tr["f"][node]]
            fv = math.nan if v is None else float(v)
            mt = tr["m"][node]
            if math.isnan(fv) and mt != 2:
                fv = 0.0
            if (mt == 1 and abs(fv) <= 1e-35) or (mt == 2 and math.isnan(fv)):
                node = tr["l"][node] if tr["d"][node] else tr["r"][node]
            else:
                node = tr["l"][node] if fv <= tr["t"][node] else tr["r"][node]
        total += tr["v"][~node]
    return total


def sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


def run() -> dict[str, Any]:
    import lightgbm as lgb

    from poshan.risk.dataset import load_or_build

    s = get_settings()
    meta = json.loads((s.artifacts_dir / "model" / "meta.json").read_text(encoding="utf-8"))
    booster = lgb.Booster(model_file=str(s.artifacts_dir / "model" / "lgbm.txt"))
    dump = booster.dump_model()
    if not dump["objective"].startswith("binary"):
        raise ValueError(dump["objective"])
    features = meta["features"]
    model = {
        "version": meta["version"], "features": features, "objective": "binary",
        "calibration": {"x": meta["calibration"]["x"], "y": meta["calibration"]["y"]},
        "thresholds": meta["thresholds"],
        "trees": [flatten(t) for t in dump["tree_info"]],
    }

    df, _, _ = load_or_build()
    rng = np.random.default_rng(SEED)
    pool = df[df["split"].isin(["test", "live", "val"])]
    rows = pool.iloc[rng.choice(len(pool), size=min(N_FIXTURES, len(pool)), replace=False)]
    X = rows[features].to_numpy(float)
    p_raw = np.asarray(booster.predict(X))
    p_cal = calibrate.apply(meta["calibration"], p_raw)
    fixtures = []
    worst = 0.0
    for i in range(len(X)):
        x = [None if math.isnan(v) else float(v) for v in X[i]]
        ref = sigmoid(raw_score(model, x))
        worst = max(worst, abs(ref - float(p_raw[i])))
        fixtures.append({"x": x, "p_raw": float(p_raw[i]), "p": float(p_cal[i])})
    if worst > 1e-9:
        raise AssertionError(f"exported trees disagree with LightGBM (max |dp| = {worst:.2e})")

    out = FRONTEND_LIB / "riskjs"
    out.mkdir(parents=True, exist_ok=True)
    (out / "model.json").write_text(json.dumps(model, separators=(",", ":")), encoding="utf-8", newline="\n")
    (out / "fixtures.json").write_text(json.dumps({"version": meta["version"], "features": features,
                                                   "rows": fixtures}, separators=(",", ":")), encoding="utf-8", newline="\n")
    (FRONTEND_LIB / "rules").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RULES_PATH, FRONTEND_LIB / "rules" / "rules.json")
    from poshan.dq import export_js as growth_js

    growth_js.run()  # on-device z-score / data-quality parity fixtures and messages
    size = (out / "model.json").stat().st_size
    print(f"exported {len(model['trees'])} trees ({size / 1024:.0f} KB), {len(fixtures)} fixtures, "
          f"python parity max |dp| {worst:.1e}")
    return {"trees": len(model["trees"]), "bytes": size, "parity": worst}


def main() -> None:
    run()


if __name__ == "__main__":
    main()

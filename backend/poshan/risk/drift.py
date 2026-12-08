"""Feature drift -> artifacts/evidence/drift.json (pipeline-only).

Population stability index (PSI) per feature between the training window and the last 4 weeks of
snapshots (scored but not yet labelled). Bins are training deciles plus a separate bin for missing
values. Conventional reading: < 0.10 stable, 0.10-0.25 watch, > 0.25 investigate. Seasonal features
are expected to move because the training window and the current window cover different months.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

from poshan.core.config import get_settings
from poshan.features.snapshot import FEATURES, MODEL_FEATURES

EPS = 1e-4
SEASONAL = {"month_sin", "month_cos", "monsoon"}
UNIT_INTERVAL = {"hcm_attendance_4w"}


def psi(ref: np.ndarray, cur: np.ndarray, bins: int = 10, unit_interval: bool = False) -> float:
    ref_ok, cur_ok = ref[~np.isnan(ref)], cur[~np.isnan(cur)]
    if unit_interval:
        # fractions such as attendance take discrete values that shift with the number of working days
        # in a month; equal-width bins avoid reading that as drift
        edges = np.linspace(0, 1, bins + 1)
    else:
        edges = np.unique(np.quantile(ref_ok, np.linspace(0, 1, bins + 1))) if len(ref_ok) else np.array([])
    if len(edges) < 2:
        cuts = np.array([-np.inf, np.inf])
    else:
        cuts = np.concatenate([[-np.inf], edges[1:-1], [np.inf]])

    def dist(v: np.ndarray, ok: np.ndarray) -> np.ndarray:
        counts = np.histogram(ok, bins=cuts)[0].astype(float)
        counts = np.append(counts, float(np.isnan(v).sum()))
        return np.maximum(counts / max(1, len(v)), EPS)

    a, e = dist(cur, cur_ok), dist(ref, ref_ok)
    return float(np.sum((a - e) * np.log(a / e)))


def status(v: float) -> str:
    return "stable" if v < 0.10 else "watch" if v < 0.25 else "investigate"


def run() -> dict[str, Any]:
    from poshan.risk.dataset import load_or_build

    s = get_settings()
    df, _, _ = load_or_build()
    ref = df[df["split"] == "train"]
    start = pd.Timestamp(s.demo_today - timedelta(days=28))
    cur = df[df["as_of"] > start]
    rows = []
    for f in FEATURES:
        r, c = ref[f].to_numpy(float), cur[f].to_numpy(float)
        v = psi(r, c, unit_interval=f in UNIT_INTERVAL)
        rows.append({
            "feature": f, "model_input": f in MODEL_FEATURES, "psi": round(v, 4), "status": status(v),
            "seasonal": f in SEASONAL,
            "ref_mean": None if np.isnan(r).all() else round(float(np.nanmean(r)), 3),
            "cur_mean": None if np.isnan(c).all() else round(float(np.nanmean(c)), 3),
            "ref_missing": round(float(np.isnan(r).mean()), 3), "cur_missing": round(float(np.isnan(c).mean()), 3),
        })
    rows.sort(key=lambda x: -float(x["psi"]))  # type: ignore[arg-type]
    flagged = [r["feature"] for r in rows if r["status"] != "stable" and r["model_input"] and not r["seasonal"]]
    report = {
        "synthetic": True,
        "method": "PSI, training deciles + missing bin; <0.10 stable, 0.10-0.25 watch, >0.25 investigate",
        "reference": {"window": f"{ref['as_of'].min().date()} to {ref['as_of'].max().date()}", "snapshots": len(ref)},
        "current": {"window": f"{(start + pd.Timedelta(days=1)).date()} to {s.demo_today}", "snapshots": len(cur)},
        "features": rows,
        "non_seasonal_inputs_needing_attention": flagged,
        "note": ("Seasonal features move by design (training covers Dec-Jul, the current window is Nov-Dec). "
                 "Retraining is triggered by sustained drift in non-seasonal inputs or a drop in calibration on "
                 "newly labelled weeks."),
    }
    (s.artifacts_dir / "evidence" / "drift.json").write_text(json.dumps(report, indent=1), encoding="utf-8", newline="\n")
    print("drift:", [(r["feature"], r["psi"], r["status"]) for r in rows[:8]], "attention:", flagged)
    return report


def main() -> None:
    run()


if __name__ == "__main__":
    main()

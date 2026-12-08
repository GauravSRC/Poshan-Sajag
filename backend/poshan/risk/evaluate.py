"""Evaluate the forecaster against today's practice -> artifacts/evidence/model_eval.json (pipeline-only).

Baselines
- B0, today's status rule: a child is acted on once a measurement shows MAM/SAM (lead time 0 by design)
- B1, growth-only logistic regression (measurements only)
- B2, the full model

Snapshot metrics (AUROC, AUPRC, Brier, ECE with 15 bins, precision@5 per AWC-week, recall at
capacity) are computed on the out-of-time test window and on the four held-out AWCs. Event metrics
(lead time, share flagged >= 30 days early) follow every new MAM/SAM onset whose 60-day look-back lies
after the training window, with 95% bootstrap intervals that resample AWCs. All figures are measured
on synthetic data: they validate the pipeline, they are not real-world performance.
"""

from __future__ import annotations

import json
import pickle
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from poshan.core.config import get_settings
from poshan.features.child_data import ChildData
from poshan.features.snapshot import MODEL_FEATURES, MONOTONE
from poshan.risk import calibrate, rules
from poshan.risk.dataset import HORIZON_DAYS, TRAIN_END, VAL_END, cache_path, load_or_build
from poshan.risk.train import GROWTH_ONLY, choose_thresholds

K_DEFAULT = 5
K_SWEEP = (3, 5, 8)
BOOTSTRAP = 1000
SEED = 2026
NOTE = "Measured on synthetic data: validates the pipeline; not real-world performance."


@dataclass
class Scored:
    df: pd.DataFrame                 # every eligible snapshot with p1/p2 (calibrated) and raw2
    meta: dict[str, Any]
    b1_thresholds: dict[str, float]
    kids: list[ChildData]


def load_scored() -> Scored:
    import lightgbm as lgb

    s = get_settings()
    df, kids, _ = load_or_build()
    meta = json.loads((s.artifacts_dir / "model" / "meta.json").read_text(encoding="utf-8"))
    booster = lgb.Booster(model_file=str(s.artifacts_dir / "model" / "lgbm.txt"))
    b1, cal1 = pickle.loads(cache_path("b1.pkl").read_bytes())
    df = df.copy()
    df["raw2"] = booster.predict(df[MODEL_FEATURES].to_numpy(float))
    df["p2"] = calibrate.apply(meta["calibration"], df["raw2"].to_numpy())
    df["p1"] = calibrate.apply(cal1, b1.predict(df[GROWTH_ONLY].to_numpy(float)))
    va = df[df["split"] == "val"]
    b1_th = choose_thresholds(va["p1"].to_numpy(), va["label"].to_numpy(int))
    return Scored(df, meta, b1_th, kids)


# --------------------------------------------------------------------------- snapshot metrics
def discrimination(y: np.ndarray, p: np.ndarray) -> dict[str, Any]:
    from sklearn.metrics import average_precision_score, roc_auc_score

    return {
        "n": int(len(y)), "positives": int(y.sum()), "prevalence": round(float(y.mean()), 4),
        "auroc": round(float(roc_auc_score(y, p)), 4), "auprc": round(float(average_precision_score(y, p)), 4),
        "brier": round(float(np.mean((p - y) ** 2)), 4), "ece_15": round(calibrate.ece(p, y, 15), 4),
    }


def topk(d: pd.DataFrame, col: str, k: int) -> dict[str, float]:
    """Precision@k per AWC-week (mean over AWC-weeks) and recall at capacity (share of all positive
    snapshots that make their AWC's top-k list that week)."""
    r = d.groupby(["awc", "as_of"])[col].rank(ascending=False, method="first")
    top = d[r <= k]
    per_week = top.groupby(["awc", "as_of"])["label"].mean()
    return {"k": k, "precision_at_k": round(float(per_week.mean()), 4),
            "recall_at_capacity": round(float(top["label"].sum() / max(1, d["label"].sum())), 4),
            "awc_weeks": int(len(per_week))}


def threshold_metrics(y: np.ndarray, p: np.ndarray, t: float) -> dict[str, float]:
    sel = p >= t
    return {"threshold": round(t, 3), "flag_rate": round(float(sel.mean()), 4),
            "precision": round(float(y[sel].mean()) if sel.any() else 0.0, 4),
            "recall": round(float(y[sel].sum() / max(1, y.sum())), 4)}


# --------------------------------------------------------------------------- event metrics
def onsets(kids: list[ChildData], start: date, end: date) -> list[tuple[str, str, date]]:
    """New MAM/SAM episodes: a validated MAM/SAM reading (6-59 months) right after a normal one."""
    out = []
    for cd in kids:
        prev = None
        for m in cd.measurements:
            if not m.valid or m.z is None:
                continue
            st = rules.classify(m.z.age_months, m.z.whz, m.z.waz, m.muac_mm, m.oedema).status
            if st is None:
                continue
            if prev == "normal" and st in ("MAM", "SAM") and start <= m.on <= end and 6 <= cd.age_months(m.on) < 60:
                out.append((cd.child_id, cd.awc, m.on))
            prev = st
    return out


def flags(d: pd.DataFrame, col: str, k: int | None = None, threshold: float | None = None) -> pd.Series:
    if k is not None:
        return d.groupby(["awc", "as_of"])[col].rank(ascending=False, method="first") <= k
    assert threshold is not None
    return d[col] >= threshold


def lead_times(d: pd.DataFrame, flagged: pd.Series, events: list[tuple[str, str, date]]) -> np.ndarray:
    """Days between the first flag in the 60 days before onset and the onset (0 = not flagged early)."""
    f = d.loc[flagged, ["child_id", "as_of"]]
    first: dict[str, list[pd.Timestamp]] = {}
    for cid, g in f.groupby("child_id"):
        first[str(cid)] = sorted(g["as_of"])
    out = []
    for cid, _, on in events:
        o = pd.Timestamp(on)
        lo = o - pd.Timedelta(days=HORIZON_DAYS)
        hits = [t for t in first.get(cid, []) if lo <= t < o]
        out.append((o - hits[0]).days if hits else 0)
    return np.asarray(out, dtype=float)


def summarize(leads: np.ndarray) -> dict[str, float]:
    if len(leads) == 0:
        return {"n": 0}
    return {"n": int(len(leads)), "median_lead_days": float(np.median(leads)),
            "mean_lead_days": round(float(leads.mean()), 1),
            "pct_flagged_ge30d": round(float((leads >= 30).mean()), 4),
            "pct_flagged_before_onset": round(float((leads > 0).mean()), 4)}


def bootstrap_awc(events: list[tuple[str, str, date]], series: dict[str, np.ndarray],
                  reps: int = BOOTSTRAP) -> dict[str, Any]:
    """95% intervals resampling AWCs (the unit a deployment is rolled out to)."""
    rng = np.random.default_rng(SEED)
    awcs = sorted({a for _, a, _ in events})
    idx_by_awc = {a: np.array([i for i, (_, x, _) in enumerate(events) if x == a]) for a in awcs}
    stats: dict[str, list[float]] = {}
    for _ in range(reps):
        pick = rng.choice(len(awcs), size=len(awcs), replace=True)
        idx = np.concatenate([idx_by_awc[awcs[j]] for j in pick])
        for name, leads in series.items():
            sub = leads[idx]
            stats.setdefault(f"{name}.median_lead_days", []).append(float(np.median(sub)))
            stats.setdefault(f"{name}.pct_flagged_ge30d", []).append(float((sub >= 30).mean()))
        if "B2" in series and "B1" in series:
            stats.setdefault("B2_minus_B1.pct_flagged_ge30d", []).append(
                float((series["B2"][idx] >= 30).mean() - (series["B1"][idx] >= 30).mean()))
            stats.setdefault("B2_minus_B1.mean_lead_days", []).append(
                float(series["B2"][idx].mean() - series["B1"][idx].mean()))
    return {k: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]
            for k, v in stats.items()}


# --------------------------------------------------------------------------- monotonicity
STEP = {"whz": 0.5, "waz": 0.5, "muacz": 0.5, "muac_mm": 5.0, "whz_slope_60": 0.3, "whz_slope_120": 0.3,
        "wt_velocity_ratio": 0.3, "months_flat": 1.0, "thr_missed_3": 1.0, "thr_missed_consecutive": 1.0,
        "days_since_illness": 14.0, "illness_since_measure": 1.0, "sibling_sam": 1.0, "lbw": 1.0, "migration": 1.0}


def monotonicity(predict: Any, X: np.ndarray, features: list[str]) -> dict[str, Any]:
    """Move each constrained feature in its risk-raising direction; the score must never fall."""
    base = predict(X)
    out = {}
    for f, direction in MONOTONE.items():
        if f not in features:
            continue
        j = features.index(f)
        X2 = X.copy()
        X2[:, j] = X2[:, j] + direction * STEP.get(f, 1.0)
        ok = ~np.isnan(X[:, j])
        diff = predict(X2)[ok] - base[ok]
        out[f] = {"direction": "higher raises risk" if direction > 0 else "lower raises risk",
                  "checked": int(ok.sum()), "violations": int((diff < -1e-12).sum())}
    total = sum(int(v["violations"]) for v in out.values())
    return {"features": out, "violations": total}


# --------------------------------------------------------------------------- report
def run() -> dict[str, Any]:
    import lightgbm as lgb

    s = get_settings()
    sc = load_scored()
    df, meta = sc.df, sc.meta
    th2 = meta["thresholds"]
    th1 = sc.b1_thresholds
    lab = df[df["label"].notna()].copy()
    lab["label"] = lab["label"].astype(int)
    sets = {
        "validation (calibration fit)": lab[lab["split"] == "val"],
        "test: out-of-time, AWCs seen in training": lab[(lab["split"] == "test") & ~lab["held_out_awc"]],
        "test: out-of-time, held-out AWCs": lab[(lab["split"] == "test") & lab["held_out_awc"]],
        "held-out AWCs, training period": lab[lab["split"].isin(["heldout_train", "heldout_val"])],
    }
    snapshot: dict[str, Any] = {}
    for name, d in sets.items():
        y = d["label"].to_numpy(int)
        snapshot[name] = {
            "B2": {**discrimination(y, d["p2"].to_numpy()), **{"top5": topk(d, "p2", K_DEFAULT)},
                   "at_rising_threshold": threshold_metrics(y, d["p2"].to_numpy(), th2["rising"])},
            "B1": {**discrimination(y, d["p1"].to_numpy()), **{"top5": topk(d, "p1", K_DEFAULT)},
                   "at_rising_threshold": threshold_metrics(y, d["p1"].to_numpy(), th1["rising"])},
            "B0": {"note": "flags only children already MAM/SAM; every snapshot here is not yet MAM/SAM, so "
                           "it flags none of them", "recall_at_capacity": 0.0},
        }
    test_all = lab[lab["split"] == "test"]
    reliability = {"validation": calibrate.reliability(sets["validation (calibration fit)"]["p2"].to_numpy(),
                                                       sets["validation (calibration fit)"]["label"].to_numpy()),
                   "test": calibrate.reliability(test_all["p2"].to_numpy(), test_all["label"].to_numpy())}

    # event-level: onsets whose look-back window starts after the training window
    start = TRAIN_END + timedelta(days=HORIZON_DAYS + 1)
    events = onsets(sc.kids, start, s.demo_today)
    scope = df[df["as_of"] > pd.Timestamp(TRAIN_END)]
    series = {"B0": np.zeros(len(events))}
    sweep: dict[str, Any] = {}
    for k in K_SWEEP:
        l1 = lead_times(scope, flags(scope, "p1", k=k), events)
        l2 = lead_times(scope, flags(scope, "p2", k=k), events)
        sweep[f"top{k}_per_awc_week"] = {"B1": summarize(l1), "B2": summarize(l2)}
        if k == K_DEFAULT:
            series["B1"], series["B2"] = l1, l2
    l1t = lead_times(scope, flags(scope, "p1", threshold=th1["rising"]), events)
    l2t = lead_times(scope, flags(scope, "p2", threshold=th2["rising"]), events)
    sweep["rising_threshold"] = {"B1": {**summarize(l1t), "threshold": th1["rising"]},
                                 "B2": {**summarize(l2t), "threshold": th2["rising"]}}
    held = np.array([a in set(meta["splits"]["held_out_awcs"]) for _, a, _ in events])
    event_metrics = {
        "window": {"onsets_from": start.isoformat(), "onsets_to": s.demo_today.isoformat(),
                   "lookback_days": HORIZON_DAYS, "onsets": len(events), "onsets_in_held_out_awcs": int(held.sum())},
        "primary": f"top{K_DEFAULT}_per_awc_week",
        "B0": summarize(series["B0"]),
        "B1": summarize(series["B1"]),
        "B2": summarize(series["B2"]),
        "held_out_awcs_only": {"B1": summarize(series["B1"][held]), "B2": summarize(series["B2"][held])},
        "ci95_bootstrap_awcs": bootstrap_awc(events, series),
        "sweep": sweep,
    }

    booster = lgb.Booster(model_file=str(s.artifacts_dir / "model" / "lgbm.txt"))
    rng = np.random.default_rng(SEED)
    sample = test_all.iloc[rng.choice(len(test_all), size=min(1000, len(test_all)), replace=False)]
    mono = monotonicity(lambda X: np.asarray(booster.predict(X)), sample[MODEL_FEATURES].to_numpy(float),
                        MODEL_FEATURES)

    from poshan.risk.fairness import subgroup_tables

    report = {
        "synthetic": True, "note": NOTE, "model_version": meta["version"], "generated_for": s.demo_today.isoformat(),
        "horizon_days": HORIZON_DAYS,
        "splits": {**meta["splits"], "val_from": (TRAIN_END + timedelta(days=1)).isoformat(),
                   "val_to": VAL_END.isoformat()},
        "thresholds": {"B2": th2, "B1": th1},
        "snapshot_metrics": snapshot,
        "reliability_15_bins": reliability,
        "event_metrics": event_metrics,
        "monotonicity": mono,
        "subgroups_test": subgroup_tables(test_all, th2["rising"]),
    }
    out = s.artifacts_dir / "evidence" / "model_eval.json"
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    _save_val_set(s.artifacts_dir / "model" / "val_set.npz", sets["validation (calibration fit)"])
    _print(report)
    return report


def _save_val_set(path: Any, d: pd.DataFrame) -> None:
    """Validation features + labels so the test suite can re-check calibration of the shipped model."""
    np.savez_compressed(path, X=d[MODEL_FEATURES].to_numpy(float), y=d["label"].to_numpy(np.int8),
                        features=np.array(MODEL_FEATURES))


def _print(r: dict[str, Any]) -> None:
    for name, v in r["snapshot_metrics"].items():
        b2, b1 = v["B2"], v["B1"]
        print(f"{name}: n={b2['n']} B2 auroc {b2['auroc']} auprc {b2['auprc']} ece {b2['ece_15']} "
              f"p@5 {b2['top5']['precision_at_k']} | B1 auroc {b1['auroc']} auprc {b1['auprc']} "
              f"p@5 {b1['top5']['precision_at_k']}")
    e = r["event_metrics"]
    print("events:", e["window"])
    for b in ("B0", "B1", "B2"):
        print(" ", b, e[b])
    print("  CI:", e["ci95_bootstrap_awcs"])
    for k, v in e["sweep"].items():
        print(" ", k, "B1", v["B1"], "| B2", v["B2"])
    print("monotonicity violations:", r["monotonicity"]["violations"])


def main() -> None:
    run()


if __name__ == "__main__":
    main()

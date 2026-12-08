"""Backtest: today's practice vs a daily risk list -> artifacts/evidence/backtest.json (pipeline-only).

Policy A (today): a child is acted on when a growth-monitoring reading shows MAM/SAM.
Policy B (Poshan Sajag): Policy A, plus each week the worker visits the top-k children on the AWC's
risk list (k = 5; a child visited is not re-listed for 14 days, the re-weigh interval).

Replayed on the synthetic block over onsets whose 60-day look-back lies after the training window.
95% intervals resample AWCs. This measures how early children would have been reached, not what the
visit would have achieved; that effect is an assumption in the Impact Simulator.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

from poshan.core.config import get_settings
from poshan.risk.dataset import HORIZON_DAYS, TRAIN_END
from poshan.risk.evaluate import SEED, flags, lead_times, load_scored, onsets, summarize

K = 5
REVISIT_DAYS = 14
REPS = 1000


def list_visits(d: pd.DataFrame, col: str, k: int = K) -> pd.DataFrame:
    """Weekly top-k visits per AWC with a 14-day no-repeat rule."""
    out = []
    last: dict[str, pd.Timestamp] = {}
    for (_awc, week), g in d.sort_values("as_of").groupby(["awc", "as_of"], sort=True):
        g = g[[(c not in last) or (week - last[c]).days >= REVISIT_DAYS for c in g["child_id"]]]
        top = g.nlargest(k, col)
        for _, r in top.iterrows():
            last[r["child_id"]] = week
            out.append({"awc": r["awc"], "child_id": r["child_id"], "as_of": week, "label": r["label"]})
    return pd.DataFrame(out)


def _metrics(leads: np.ndarray, visits: pd.DataFrame, weeks: int, awcs: int) -> dict[str, Any]:
    lab = visits[visits["label"].notna()]
    prec = float(lab["label"].astype(int).mean()) if len(lab) else 0.0
    return {**summarize(leads),
            "list_visits": int(len(visits)),
            "list_visits_per_awc_week": round(len(visits) / max(1, weeks * awcs), 2),
            "share_of_list_visits_reaching_a_future_case": round(prec, 4),
            "list_visits_per_future_case": round(1 / prec, 2) if prec else None}


def run() -> dict[str, Any]:
    s = get_settings()
    sc = load_scored()
    df = sc.df
    start = TRAIN_END + timedelta(days=HORIZON_DAYS + 1)
    events = onsets(sc.kids, start, s.demo_today)
    scope = df[df["as_of"] > pd.Timestamp(TRAIN_END)]
    weeks = scope["as_of"].nunique()
    awcs = sorted(scope["awc"].unique())

    lead_b = lead_times(scope, flags(scope, "p2", k=K), events)
    lead_b1 = lead_times(scope, flags(scope, "p1", k=K), events)
    visits_b = list_visits(scope, "p2")
    visits_b1 = list_visits(scope, "p1")
    lead_a = np.zeros(len(events))

    policy_a = {**summarize(lead_a), "list_visits": 0, "visits_per_true_case": 1.0,
                "note": "acts only after MAM/SAM is measured; every action reaches a true case, but at onset"}
    policy_b = _metrics(lead_b, visits_b, weeks, len(awcs))
    growth_only = _metrics(lead_b1, visits_b1, weeks, len(awcs))

    # bootstrap over AWCs
    rng = np.random.default_rng(SEED)
    ev_awc = np.array([a for _, a, _ in events])
    stats: dict[str, list[float]] = {}
    vb = visits_b.groupby("awc")
    for _ in range(REPS):
        pick = rng.choice(awcs, size=len(awcs), replace=True)
        idx = np.concatenate([np.where(ev_awc == a)[0] for a in pick])
        sub = lead_b[idx]
        stats.setdefault("median_lead_days", []).append(float(np.median(sub)) if len(sub) else 0.0)
        stats.setdefault("pct_flagged_ge30d", []).append(float((sub >= 30).mean()) if len(sub) else 0.0)
        stats.setdefault("pct_flagged_before_onset", []).append(float((sub > 0).mean()) if len(sub) else 0.0)
        v = pd.concat([vb.get_group(a) for a in pick if a in vb.groups])
        lab = v[v["label"].notna()]["label"].astype(int)
        if lab.mean() > 0:
            stats.setdefault("list_visits_per_future_case", []).append(float(1 / lab.mean()))
    ci = {k: [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]
          for k, v in stats.items()}

    by_capacity = []
    for k in range(1, 11):
        lead = lead_times(scope, flags(scope, "p2", k=k), events)
        sm = summarize(lead)
        by_capacity.append({"k": k, "pct_flagged_before_onset": sm["pct_flagged_before_onset"],
                            "pct_flagged_ge30d": sm["pct_flagged_ge30d"], "median_lead_days": sm["median_lead_days"]})
    days = (s.demo_today - start).days
    incidence = {"onsets": len(events), "children": int(scope["child_id"].nunique()), "days": days,
                 "per_1000_children_per_year": round(len(events) / scope["child_id"].nunique() * 1000 * 365 / days, 1),
                 "note": "synthetic block, post-monsoon window annualised; not a real-world incidence"}

    report = {
        "synthetic": True,
        "note": "Replay on synthetic data; validates the method, not a measured field effect.",
        "model_version": sc.meta["version"],
        "window": {"onsets_from": start.isoformat(), "onsets_to": s.demo_today.isoformat(), "onsets": len(events),
                   "awcs": len(awcs), "weeks": int(weeks)},
        "k": K, "revisit_days": REVISIT_DAYS,
        "policy_a_today": policy_a,
        "policy_b_poshan_sajag": {**policy_b, "ci95_bootstrap_awcs": ci},
        "ablation_growth_only_list": growth_only,
        "by_capacity": by_capacity,
        "incidence": incidence,
        "headline": {
            "onsets_flagged_before_onset": f"{policy_b['pct_flagged_before_onset'] * 100:.0f}% vs 0% today",
            "onsets_flagged_30_days_early": f"{policy_b['pct_flagged_ge30d'] * 100:.0f}% vs 0% today",
            "median_lead_days": f"{policy_b['median_lead_days']:.0f} days vs 0 today",
            "extra_visits_per_awc_week": policy_b["list_visits_per_awc_week"],
        },
    }
    (s.artifacts_dir / "evidence" / "backtest.json").write_text(json.dumps(report, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({"A": policy_a, "B": policy_b, "B1-list": growth_only, "ci": ci}, indent=1))
    return report


def main() -> None:
    run()


if __name__ == "__main__":
    main()

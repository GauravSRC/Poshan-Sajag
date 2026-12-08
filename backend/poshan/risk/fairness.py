"""Fairness audit -> artifacts/evidence/fairness.json (pipeline-only).

Sex and the synthetic social group are never model inputs; they are kept only for this audit. On the
out-of-time test window we compare, per subgroup, recall at the rising-risk cut-off (share of children
who went on to MAM/SAM within 60 days that the model had flagged), precision, flag rate, calibration
and AUROC. Target: recall gap <= 5 percentage points by sex and by social group; when it is missed,
the report says so and gives the bootstrap interval and the case-mix difference behind it.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from poshan.core.config import get_settings
from poshan.risk import calibrate

GAP_TARGET = 0.05
SEED = 2026
# children whose Family ID record did not link have no recorded group: reported, not part of the gap
UNLINKED = "unlinked"


def _row(d: pd.DataFrame, threshold: float) -> dict[str, Any]:
    from sklearn.metrics import roc_auc_score

    y = d["label"].to_numpy(int)
    p = d["p2"].to_numpy()
    sel = p >= threshold
    pos = y == 1
    return {
        "n": int(len(d)), "children": int(d["child_id"].nunique()), "positives": int(pos.sum()),
        "prevalence": round(float(y.mean()), 4) if len(y) else None,
        "recall": round(float(sel[pos].mean()), 4) if pos.any() else None,
        "precision": round(float(y[sel].mean()), 4) if sel.any() else None,
        "flag_rate": round(float(sel.mean()), 4) if len(y) else None,
        "mean_predicted": round(float(p.mean()), 4) if len(y) else None,
        "ece_15": round(calibrate.ece(p, y), 4) if len(y) else None,
        "auroc": round(float(roc_auc_score(y, p)), 4) if 0 < pos.sum() < len(y) else None,
    }


def subgroup_tables(d: pd.DataFrame, threshold: float) -> dict[str, Any]:
    d = d.copy()
    d["label"] = d["label"].astype(int)
    d["audit_social_group"] = d["audit_social_group"].fillna(UNLINKED)
    out: dict[str, Any] = {"overall": _row(d, threshold)}
    for col, name in (("audit_sex", "sex"), ("audit_social_group", "social_group"), ("awc", "awc")):
        out[name] = {str(k): _row(g, threshold) for k, g in d.groupby(col, dropna=False)}
    return out


def recall_gap_ci(d: pd.DataFrame, col: str, threshold: float, reps: int = 1000) -> list[float]:
    """95% interval of (max - min) subgroup recall, resampling children."""
    rng = np.random.default_rng(SEED)
    pos = d[d["label"] == 1]
    kids = pos["child_id"].unique()
    by_child = {c: g for c, g in pos.groupby("child_id")}
    gaps = []
    for _ in range(reps):
        sample = pd.concat([by_child[c] for c in rng.choice(kids, size=len(kids), replace=True)])
        r = sample.groupby(col)["p2"].apply(lambda s: float((s >= threshold).mean()))
        if len(r) > 1:
            gaps.append(float(r.max() - r.min()))
    return [round(float(np.percentile(gaps, 2.5)), 4), round(float(np.percentile(gaps, 97.5)), 4)]


def audit(test: pd.DataFrame, threshold: float, muac_only: pd.Series | None = None) -> dict[str, Any]:
    """`muac_only` (aligned with `test`): the outcome reading met the case definition by MUAC alone."""
    tables = subgroup_tables(test, threshold)
    findings: dict[str, Any] = {}
    for name, col in (("sex", "audit_sex"), ("social_group", "audit_social_group")):
        rows = {k: v for k, v in tables[name].items() if v["recall"] is not None and k != UNLINKED}
        rec = {k: v["recall"] for k, v in rows.items()}
        gap = round(max(rec.values()) - min(rec.values()), 4)
        prev = {k: v["prevalence"] for k, v in rows.items()}
        meets = gap <= GAP_TARGET
        known = test[test[col].notna()].assign(label=lambda x: x["label"].astype(int))
        lo, hi = recall_gap_ci(known, col, threshold)
        pos = known[known["label"] == 1]
        start_whz = {str(k): round(float(v), 2) for k, v in pos.groupby(col)["whz"].mean().items()}
        muac_share: dict[str, float] = {}
        if muac_only is not None:
            m = muac_only.loc[pos.index]
            muac_share = {str(k): round(float(v), 3) for k, v in m.groupby(pos[col]).mean().items()}
        if meets:
            why = "Recall gap is within the 5-point target."
        else:
            hi_g = max(rec, key=lambda k: rec[k])
            lo_g = min(rec, key=lambda k: rec[k])
            parts = [f"Gap of {gap * 100:.1f} points exceeds the 5-point target "
                     f"(95% CI {lo * 100:.1f}-{hi * 100:.1f} points; the interval is wide because cases are few).",
                     f"Children who went on to MAM/SAM started from mean WHZ {start_whz.get(lo_g)} in group {lo_g} "
                     f"vs {start_whz.get(hi_g)} in group {hi_g}."]
            if muac_share:
                parts.append("Share of those outcomes met by MUAC alone (fixed 125 mm cut-off): "
                             + ", ".join(f"{k} {v * 100:.0f}%" for k, v in muac_share.items()) + ".")
            parts.append("The attribute is not a model input. Next step: re-check the gap on real pilot data and "
                         "review the cut-off with programme officers before changing anything.")
            why = " ".join(parts)
        unl = tables[name].get(UNLINKED)
        findings[name] = {"recall_by_group": rec, "prevalence_by_group": prev, "recall_gap": gap,
                          "recall_gap_ci95": [lo, hi], "meets_target": meets,
                          "mean_whz_of_future_cases": start_whz, "muac_only_outcome_share": muac_share,
                          "unlinked": None if unl is None else {"n": unl["n"], "recall": unl["recall"]},
                          "explanation": why}
    return {"target_recall_gap": GAP_TARGET, "findings": findings, "tables": tables}


def muac_only_outcomes(test: pd.DataFrame, kids: list[Any]) -> pd.Series:
    from poshan.risk import rules

    km = {k.child_id: k for k in kids}
    out = []
    for cid, onset in zip(test["child_id"], test["onset"], strict=True):
        flag = False
        if pd.notna(onset):
            m = next((m for m in km[cid].measurements if m.on == onset.date() and m.valid and m.z), None)
            if m is not None:
                codes = rules.classify(m.z.age_months, m.z.whz, m.z.waz, m.muac_mm, m.oedema).codes
                flag = bool(codes) and all(c.endswith("MUAC") for c in codes)
        out.append(flag)
    return pd.Series(out, index=test.index, dtype=float)


def run() -> dict[str, Any]:
    from poshan.risk.evaluate import load_scored

    s = get_settings()
    sc = load_scored()
    test = sc.df[(sc.df["split"] == "test") & sc.df["label"].notna()].copy()
    report = {
        "synthetic": True,
        "note": "Sex and social group are not model inputs. Synthetic data; validates the audit pipeline only.",
        "model_version": sc.meta["version"], "split": "test (out-of-time)",
        "threshold": sc.meta["thresholds"]["rising"],
        **audit(test, sc.meta["thresholds"]["rising"], muac_only_outcomes(test, sc.kids)),
    }
    (s.artifacts_dir / "evidence" / "fairness.json").write_text(json.dumps(report, indent=1, ensure_ascii=False),
                                                                encoding="utf-8", newline="\n")
    for k, v in report["findings"].items():
        print(k, v["recall_by_group"], "gap", v["recall_gap"], v["recall_gap_ci95"], "meets", v["meets_target"])
    return report


def main() -> None:
    run()


if __name__ == "__main__":
    main()

"""Model card -> docs/MODEL_CARD.md and artifacts/evidence/model_card.json (pipeline-only).

Generated from the evidence files so the numbers in the card are always the numbers the pipeline
measured.
"""

from __future__ import annotations

import json
from typing import Any

from poshan.core.config import BACKEND_DIR, get_settings

DOCS = BACKEND_DIR.parent / "docs"


def _load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((get_settings().artifacts_dir / "evidence" / name).read_text(encoding="utf-8"))
    return data


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:.1f}%"


def _limitations(ev: dict[str, Any], fair: dict[str, Any]) -> list[str]:
    out = ["All metrics are measured on synthetic data simulated from assumed mechanisms (missed rations, "
           "illness, lean season, migration); they validate the pipeline, not real-world performance."]
    d = ev["event_metrics"]["ci95_bootstrap_awcs"].get("B2_minus_B1.pct_flagged_ge30d")
    if d and d[0] <= 0:
        out.append("On this data the full model's lead-time gain over a growth-only model is modest and its 95% "
                   f"interval ({d[0] * 100:.1f} to {d[1] * 100:.1f} points) includes zero; whether non-growth "
                   "signals add lift must be measured on real data.")
    held = ev["snapshot_metrics"].get("test: out-of-time, held-out AWCs", {}).get("B2", {})
    if held.get("ece_15", 0) > 0.05:
        out.append(f"Held-out centres are less well calibrated (ECE {held['ece_15']:.3f} vs "
                   f"{ev['snapshot_metrics']['validation (calibration fit)']['B2']['ece_15']:.3f} on validation); "
                   "calibration should be refitted per district in a pilot.")
    missed = [k for k, v in fair["findings"].items() if not v["meets_target"]]
    if missed:
        out.append(f"Recall gaps exceed the 5-point target for: {', '.join(missed)} (see Fairness); the intervals "
                   "are wide because cases are few.")
    out.append("Feature definitions assume monthly growth monitoring and timely data entry in source systems.")
    return out


def build() -> dict[str, Any]:
    s = get_settings()
    meta = json.loads((s.artifacts_dir / "model" / "meta.json").read_text(encoding="utf-8"))
    ev, fair, drift, bt = _load("model_eval.json"), _load("fairness.json"), _load("drift.json"), _load("backtest.json")
    sm = ev["snapshot_metrics"]
    em = ev["event_metrics"]
    return {
        "name": "Poshan Sajag 60-day wasting-risk forecaster",
        "version": meta["version"],
        "date": s.demo_today.isoformat(),
        "synthetic": True,
        "intended_use": [
            "Rank children aged 6-59 months who are not yet MAM/SAM by their chance of becoming MAM/SAM in the "
            "next 60 days, so an Anganwadi worker can visit the few children who most need a visit this week.",
            "Give the top reasons (from the model's own contributions) and route to one protocol action.",
        ],
        "out_of_scope": [
            "Not a diagnosis. SAM/MAM status always comes from WHO 2023 cut-offs (rules), never from the model.",
            "Never a gate: no ration, meal, referral or service may be withheld or delayed because of a score.",
            "Not for children under 6 months or over 59 months, or children already MAM/SAM.",
            "Not validated on real data; field use needs a supervised pilot first.",
        ],
        "model": {
            "type": "LightGBM gradient-boosted trees, binary objective, monotone constraints (basic method)",
            "features": meta["features"],
            "not_inputs": meta["excluded_from_inputs"] + meta["computed_not_input"],
            "monotone": {k: v for k, v in meta["monotone"].items() if v},
            "calibration": "centred isotonic regression on the out-of-time validation window, stored as breakpoints",
            "thresholds": meta["thresholds"],
            "boost_rounds": meta["boost_rounds"],
        },
        "data": {
            "source": "Synthetic block of 20 Anganwadi centres (see docs/DATA.md); no real child data",
            "label": "first validated MAM/SAM reading within 60 days after the snapshot date",
            "splits": meta["splits"], "n": meta["n"], "positive_rate": meta["positive_rate"],
        },
        "metrics": {
            "snapshot": sm,
            "events": {k: em[k] for k in ("window", "B0", "B1", "B2", "ci95_bootstrap_awcs", "held_out_awcs_only")},
            "monotonicity_violations": ev["monotonicity"]["violations"],
        },
        "fairness": {k: {kk: v[kk] for kk in ("recall_by_group", "recall_gap", "recall_gap_ci95", "meets_target",
                                               "explanation", "unlinked")}
                     for k, v in fair["findings"].items()},
        "drift": {"non_seasonal_inputs_needing_attention": drift["non_seasonal_inputs_needing_attention"],
                  "top": drift["features"][:5]},
        "backtest": bt["headline"],
        "limitations": _limitations(ev, fair),
        "safety": [
            "Safety rules (WHO 2023 SAM/MAM, oedema, under-6-month flag) run first and are never overridden.",
            "Abstains with 'डेटा कम — दोबारा मापें' when there are fewer than 2 valid readings in 120 days or the "
            "newest reading failed the data-quality guard.",
            "Flags for supervisor review when the probability is within ±0.05 of the rising cut-off and the "
            "contributions pull in opposite directions.",
            "AI ranking can be switched off live (AI_RANKING=false); the list then falls back to rules and overdue "
            "items.",
        ],
        "monitoring": [
            "Weekly: PSI per feature against the training window (Responsible-AI centre).",
            "Monthly, once outcomes are known: calibration (ECE) and recall at the rising cut-off overall and by "
            "sex, social group and AWC.",
            "Retrain when non-seasonal drift persists for 4 weeks or ECE on new labelled weeks exceeds 0.05.",
        ],
    }


def to_markdown(c: dict[str, Any]) -> str:
    sm = c["metrics"]["snapshot"]
    ev = c["metrics"]["events"]
    lines = [
        f"# Model card — {c['name']}",
        "",
        f"Version `{c['version']}` · generated {c['date']} by `python -m poshan.risk.model_card` · "
        "**Synthetic demo data** — every number below validates the pipeline; none is real-world performance.",
        "",
        "## Intended use", *[f"- {x}" for x in c["intended_use"]], "",
        "## Out of scope", *[f"- {x}" for x in c["out_of_scope"]], "",
        "## Model",
        f"- {c['model']['type']}; {c['model']['boost_rounds']} trees",
        f"- Inputs ({len(c['model']['features'])}): " + ", ".join(f"`{f}`" for f in c["model"]["features"]),
        "- Never inputs: " + ", ".join(f"`{f}`" for f in c["model"]["not_inputs"]),
        "- Monotone (risk can never fall as these worsen): "
        + ", ".join(f"`{k}` ({'↑' if v > 0 else '↓'})" for k, v in c["model"]["monotone"].items()),
        f"- Calibration: {c['model']['calibration']}",
        f"- Cut-offs: rising ≥ {c['model']['thresholds']['rising']}, watch ≥ {c['model']['thresholds']['watch']}, "
        f"review band ±{c['model']['thresholds']['uncertainty_band']}",
        "",
        "## Data",
        f"- {c['data']['source']}",
        f"- Label: {c['data']['label']}",
        "- Snapshots: " + ", ".join(f"{k} {v}" for k, v in c["data"]["n"].items() if v),
        f"- Out-of-time: train to {c['data']['splits']['train_end']}, validation to {c['data']['splits']['val_end']}, "
        f"test to {c['data']['splits']['test_end']}; out-of-AWC: {', '.join(c['data']['splits']['held_out_awcs'])}",
        "",
        "## Metrics (snapshot level)",
        "",
        "| Set | Model | AUROC | AUPRC | Brier | ECE (15 bins) | Precision@5 per AWC-week | Recall at capacity |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, v in sm.items():
        for b in ("B2", "B1"):
            m = v[b]
            lines.append(f"| {name} | {b} | {m['auroc']:.3f} | {m['auprc']:.3f} | {m['brier']:.3f} | {m['ece_15']:.3f} | "
                         f"{m['top5']['precision_at_k']:.2f} | {m['top5']['recall_at_capacity']:.2f} |")
    lines += [
        "",
        "B0 (today's status rule) flags none of these children: by definition it acts only once MAM/SAM is measured.",
        "",
        "## Lead time (event level, top-5 list per AWC-week)",
        "",
        f"Onsets {ev['window']['onsets_from']} → {ev['window']['onsets_to']}: {ev['window']['onsets']} new MAM/SAM episodes "
        f"({ev['window']['onsets_in_held_out_awcs']} in held-out AWCs). 95% intervals resample AWCs.",
        "",
        "| Baseline | Flagged before onset | Flagged ≥ 30 days early | Median lead (days) |",
        "|---|---|---|---|",
    ]
    ci = ev["ci95_bootstrap_awcs"]
    for b, label in (("B0", "B0 status rule (today)"), ("B1", "B1 growth-only"), ("B2", "B2 full model")):
        m = ev[b]
        c30 = ci.get(f"{b}.pct_flagged_ge30d")
        cml = ci.get(f"{b}.median_lead_days")
        lines.append(f"| {label} | {_pct(m['pct_flagged_before_onset'])} | {_pct(m['pct_flagged_ge30d'])}"
                     f"{f' ({c30[0] * 100:.0f}–{c30[1] * 100:.0f}%)' if c30 else ''} | {m['median_lead_days']:.0f}"
                     f"{f' ({cml[0]:.0f}–{cml[1]:.0f})' if cml else ''} |")
    d = ci.get("B2_minus_B1.pct_flagged_ge30d")
    if d:
        lines += ["", f"B2 − B1, share flagged ≥ 30 days early: 95% interval {d[0] * 100:.1f} to {d[1] * 100:.1f} points."]
    lines += ["", f"Monotonicity check: {c['metrics']['monotonicity_violations']} violations on 1,000 test snapshots.", "",
              "## Fairness (test window, recall at the rising cut-off)", ""]
    for k, v in c["fairness"].items():
        lines.append(f"- **{k}**: " + ", ".join(f"{g} {_pct(r)}" for g, r in v["recall_by_group"].items())
                     + f"; gap {v['recall_gap'] * 100:.1f} points (95% CI {v['recall_gap_ci95'][0] * 100:.1f}–"
                     f"{v['recall_gap_ci95'][1] * 100:.1f}); target ≤ 5 points: {'met' if v['meets_target'] else 'not met'}.")
        if not v["meets_target"]:
            lines.append(f"  {v['explanation']}")
        if v.get("unlinked"):
            lines.append(f"  Children without a linked Family ID record (no group recorded): recall "
                         f"{_pct(v['unlinked']['recall'])}.")
    lines += ["", "## Drift", "",
              "PSI against the training window (last 4 weeks): "
              + ", ".join(f"`{r['feature']}` {r['psi']:.2f} ({r['status']})" for r in c["drift"]["top"]) + ".",
              "Non-seasonal inputs needing attention: "
              + (", ".join(f"`{f}`" for f in c["drift"]["non_seasonal_inputs_needing_attention"]) or "none") + ".",
              "", "## Backtest (top-5 list vs today)", "",
              *[f"- {k.replace('_', ' ')}: {v}" for k, v in c["backtest"].items()],
              "", "## Safety", *[f"- {x}" for x in c["safety"]],
              "", "## Limitations", *[f"- {x}" for x in c["limitations"]],
              "", "## Monitoring plan", *[f"- {x}" for x in c["monitoring"]], ""]
    return "\n".join(lines)


def run() -> dict[str, Any]:
    s = get_settings()
    card = build()
    (s.artifacts_dir / "evidence" / "model_card.json").write_text(json.dumps(card, indent=1, ensure_ascii=False),
                                                                  encoding="utf-8", newline="\n")
    DOCS.mkdir(exist_ok=True)
    (DOCS / "MODEL_CARD.md").write_text(to_markdown(card), encoding="utf-8", newline="\n")
    print("model card written:", DOCS / "MODEL_CARD.md")
    return card


def main() -> None:
    run()


if __name__ == "__main__":
    main()

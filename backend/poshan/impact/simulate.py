"""Impact simulator: assumption-driven projection on top of the backtest (runtime-safe, stdlib only).

averted per 1,000 children per year = I x r(k) x c x e
  I    onset incidence per 1,000 children per year (from the synthetic replay; overridable)
  r(k) share of onsets flagged at least 30 days early with k list visits (from the backtest)
  c    action completion rate            (assumption)
  e    intervention effect               (assumption - to be measured in a pilot)
The band carries the backtest's bootstrap interval over AWCs through r(k); it does not cover
uncertainty in I, c or e - the sensitivity table shows how strongly the result depends on e and c.
"""

from __future__ import annotations

from typing import Any

# Real-world figures: only those in the project's facts table.
UP_AWCS = 189_373
CHILDREN_PER_AWC = 63
FORMULA = "averted/1000/yr = I x r(k) x c x e"
SENSITIVITY_E = (0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40)


def _row(backtest: dict[str, Any], k: int) -> dict[str, Any]:
    rows: list[dict[str, Any]] = backtest["by_capacity"]
    return next((r for r in rows if r["k"] == k), rows[-1])


def simulate(backtest: dict[str, Any], k: int = 5, effect: float = 0.20, completion: float = 0.8,
             incidence: float | None = None) -> dict[str, Any]:
    inc = incidence if incidence is not None else backtest["incidence"]["per_1000_children_per_year"]
    r = _row(backtest, k)["pct_flagged_ge30d"]
    main = backtest["policy_b_poshan_sajag"]
    lo_ci, hi_ci = main["ci95_bootstrap_awcs"]["pct_flagged_ge30d"]
    point = main["pct_flagged_ge30d"] or 1.0
    band = [inc * r * (lo_ci / point) * completion * effect, inc * min(1.0, r * (hi_ci / point)) * completion * effect]
    averted = inc * r * completion * effect
    return {
        "synthetic": True,
        "inputs": {"k": k, "effect": effect, "completion": completion, "incidence_per_1000_year": inc,
                   "share_flagged_ge30d": r},
        "assumptions": {"effect": "assumption - to be measured in pilot", "completion": "assumption",
                        "incidence": backtest["incidence"]["note"]},
        "formula": FORMULA,
        "averted_per_1000_children_year": round(averted, 2),
        "band95": [round(band[0], 2), round(band[1], 2)],
        "sensitivity_effect": [{"effect": e, "averted": round(inc * r * completion * e, 2)} for e in SENSITIVITY_E],
        "by_capacity": [{"k": x["k"], "share_flagged_ge30d": x["pct_flagged_ge30d"],
                         "averted": round(inc * x["pct_flagged_ge30d"] * completion * effect, 2)}
                        for x in backtest["by_capacity"]],
        "scale_illustration": {
            "label": "rough illustration",
            "awcs": UP_AWCS, "children_per_awc": CHILDREN_PER_AWC,
            "averted_per_year": round(averted * UP_AWCS * CHILDREN_PER_AWC / 1000, -3),
            "note": "Applies the synthetic-data rate to the number of operational AWCs in UP (Lok Sabha USQ 2174) "
                    "and the all-India average enrolment per AWC. Not a forecast.",
        },
    }

"""Evaluate the DQ guard on the synthetic block (pipeline-only; uses hidden truth columns).

Writes artifacts/evidence/dq.json: guard recall on injected gross errors, false blocks on clean
readings, and the per-centre data-quality score / heaping flag for the last 90 days.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from poshan.core.config import get_settings
from poshan.dq.guard import Reading
from poshan.dq.heaping import centre_dq
from poshan.dq.history import screen


def _opt(v: Any) -> Any:
    return None if pd.isna(v) else v


def evaluate(data_dir: Path, demo_today: date) -> dict[str, Any]:
    kids = pd.read_parquet(data_dir / "children_truth.parquet").set_index("truth_child_id")
    meas = pd.read_parquet(data_dir / "measurements.parquet")
    meas["date"] = pd.to_datetime(meas["date"]).dt.date
    by_type: dict[str, dict[str, int]] = {}
    clean_blocked = clean_total = 0
    centre_rows: dict[str, list[tuple[float | None, float | None, str]]] = {}
    for cid, g in meas.groupby("truth_child_id"):
        k = kids.loc[cid]
        dob = pd.Timestamp(k["dob"]).date()
        readings = [Reading(r.date, _opt(r.weight_kg), _opt(r.height_cm), _opt(r.muac_mm)) for r in g.itertuples()]
        for s in screen(k["sex"], dob, readings, demo_today, refs=list(g["truth_error"])):
            err = str(s.ref or "")
            if err:
                t = by_type.setdefault(err, {"injected": 0, "flagged": 0})
                t["injected"] += 1
                t["flagged"] += int(s.result.status != "ok")
            else:
                clean_total += 1
                clean_blocked += int(s.result.status == "block")
            if (demo_today - s.reading.on).days <= 90:
                centre_rows.setdefault(str(k["awc"]), []).append(
                    (s.reading.weight_kg, s.reading.height_cm, s.result.status))
    injected = sum(t["injected"] for t in by_type.values())
    flagged = sum(t["flagged"] for t in by_type.values())
    centres = {awc: centre_dq(rows).as_dict() for awc, rows in sorted(centre_rows.items())}
    return {
        "synthetic": True,
        "window_days": 90,
        "as_of": demo_today.isoformat(),
        "guard_recall_on_injected_errors": round(flagged / injected, 4) if injected else None,
        "injected_errors": injected,
        "by_error_type": by_type,
        "clean_readings": clean_total,
        "clean_readings_blocked": clean_blocked,
        "false_block_rate": round(clean_blocked / clean_total, 5) if clean_total else None,
        "centres": centres,
        "heaping_flagged": [a for a, c in centres.items() if c["heaping_flag"]],
        "since": (demo_today - timedelta(days=90)).isoformat(),
    }


def main() -> dict[str, Any]:
    s = get_settings()
    out = evaluate(s.artifacts_dir / "data", s.demo_today)
    path = s.artifacts_dir / "evidence" / "dq.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in out.items() if k != "centres"}, indent=1))
    return out


if __name__ == "__main__":
    main()

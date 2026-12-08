"""Weekly point-in-time snapshots with 60-day outcome labels (pipeline-only).

Splits
- out-of-time: train as_of <= TRAIN_END; validation (calibration + thresholds) to VAL_END;
  test to TEST_END (= DEMO_TODAY - 60 days, the last date with a complete outcome window)
- out-of-AWC: four centres never seen in training or validation
"""

from __future__ import annotations

import pickle
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from poshan.core.config import BACKEND_DIR, get_settings
from poshan.features.assemble import assemble
from poshan.features.child_data import ChildData
from poshan.features.snapshot import FEATURES, compute, onset_after

HELD_OUT_AWCS = ["AWC-04", "AWC-09", "AWC-14", "AWC-19"]
FIRST_SNAPSHOT = date(2025, 12, 15)
TRAIN_END = date(2026, 7, 5)
VAL_END = date(2026, 8, 16)
HORIZON_DAYS = 60
CACHE = BACKEND_DIR / ".cache"


def test_end(today: date) -> date:
    return today - timedelta(days=HORIZON_DAYS)


def mondays(start: date, end: date) -> list[date]:
    d = start + timedelta(days=(7 - start.weekday()) % 7)
    out = []
    while d <= end:
        out.append(d)
        d += timedelta(days=7)
    return out


def build(kids: list[ChildData], profiles: dict[str, dict[str, Any]], today: date) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    t_end = test_end(today)
    for cd in kids:
        group = profiles.get(cd.child_id, {}).get("audit_social_group")
        for as_of in mondays(FIRST_SNAPSHOT, today):
            age = cd.age_months(as_of)
            if age < 6 or age >= 60:
                continue
            snap = compute(cd, as_of)
            if not snap.eligible:
                continue
            censored = as_of > t_end
            onset = None if censored else onset_after(cd, as_of, HORIZON_DAYS)
            split = ("train" if as_of <= TRAIN_END else "val" if as_of <= VAL_END else "test" if not censored else "live")
            if cd.awc in HELD_OUT_AWCS and split in ("train", "val"):
                split = "heldout_" + split
            rows.append({
                "child_id": cd.child_id, "awc": cd.awc, "as_of": pd.Timestamp(as_of), "split": split,
                "audit_sex": cd.sex, "audit_social_group": group, "held_out_awc": cd.awc in HELD_OUT_AWCS,
                "label": None if censored else int(onset is not None),
                "onset": pd.Timestamp(onset) if onset else pd.NaT,
                **{f: snap.features[f] for f in FEATURES},
            })
    return pd.DataFrame(rows)


def load_or_build(force: bool = False) -> tuple[pd.DataFrame, list[ChildData], dict[str, dict[str, Any]]]:
    s = get_settings()
    CACHE.mkdir(exist_ok=True)
    snap_path, kids_path = CACHE / "snapshots.parquet", CACHE / "children.pkl"
    if not force and snap_path.exists() and kids_path.exists():
        kids, profiles = pickle.loads(kids_path.read_bytes())
        return pd.read_parquet(snap_path), kids, profiles
    kids, profiles = assemble(s.artifacts_dir / "data", s.artifacts_dir / "linkage", s.demo_today)
    df = build(kids, profiles, s.demo_today)
    df.to_parquet(snap_path, index=False)
    kids_path.write_bytes(pickle.dumps((kids, profiles)))
    return df, kids, profiles


def main() -> None:
    df, kids, _ = load_or_build(force=True)
    print(f"children: {len(kids)}  snapshots: {len(df)}")
    print(df.groupby("split")["label"].agg(["count", "mean"]).round(4).to_string())


def cache_path(name: str) -> Path:
    return CACHE / name


if __name__ == "__main__":
    main()

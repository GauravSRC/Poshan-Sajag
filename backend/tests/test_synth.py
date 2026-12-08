"""Checks on the committed synthetic artifacts (regenerate with python -m poshan.pipeline.build_all)."""

import json
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "artifacts" / "data"
pytestmark = pytest.mark.skipif(not (DATA / "summary.json").exists(), reason="synthetic artifacts not built")


def test_prevalence_within_targets() -> None:
    s = json.loads((DATA / "summary.json").read_text(encoding="utf-8"))
    assert s["synthetic"] is True
    assert 0.15 <= s["wasting_prevalence"] <= 0.20
    assert 0.03 <= s["severe_wasting_prevalence"] <= 0.05
    assert 0.25 <= s["stunting_prevalence"] <= 0.35
    assert s["n_awc"] == 20
    assert 1100 <= s["children_active"] <= 1350


def test_hero_cases_present() -> None:
    import pandas as pd

    kids = pd.read_parquet(DATA / "children_truth.parquet")
    heroes = dict(zip(kids["hero"].dropna(), kids.loc[kids["hero"].notna(), "awc"]))
    assert heroes == {"priya": "AWC-07", "aarav": "AWC-07", "sana": "AWC-07", "ananya": "AWC-07",
                      "kabir": "AWC-07", "deepak": "AWC-15"}


def test_every_child_appears_in_multiple_sources() -> None:
    import pandas as pd

    src = pd.read_parquet(DATA / "source_records.parquet")
    per_child = src.groupby("truth_child_id")["source"].nunique()
    assert per_child.median() >= 4
    assert set(src["source"]) == {"pt", "frs", "ekavach", "uwin", "family_id"}

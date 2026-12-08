"""The offline report and export stages run end to end on the committed artifacts.

Everything is written to a temporary copy, so the committed artifacts, docs and frontend files stay untouched.
"""

import json
import shutil

import pytest

from poshan.core.config import ARTIFACTS_DIR, get_settings
from poshan.dq import evaluate as dq_evaluate
from poshan.dq import export_js as dq_export
from poshan.impact import backtest
from poshan.risk import dataset, drift, evaluate, export_js, fairness, model_card, train


@pytest.fixture(scope="module")
def sandbox(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("pipeline")
    shutil.copytree(ARTIFACTS_DIR, tmp / "artifacts")
    mp = pytest.MonkeyPatch()
    mp.setattr(get_settings(), "artifacts_dir", tmp / "artifacts")
    mp.setattr(dataset, "CACHE", tmp / "cache")
    mp.setattr(export_js, "FRONTEND_LIB", tmp / "lib")
    mp.setattr(dq_export, "OUT", tmp / "lib" / "growth")
    mp.setattr(model_card, "DOCS", tmp / "docs")
    yield tmp
    mp.undo()


def _evidence(tmp, name: str) -> dict:
    return json.loads((tmp / "artifacts" / "evidence" / f"{name}.json").read_text(encoding="utf-8"))


def test_reports_reproduce_the_committed_evidence(sandbox) -> None:
    dq_evaluate.main()
    train.run()  # retrains into the sandbox; also writes the baseline the evaluation compares against
    evaluate.run()
    fairness.run()
    drift.run()
    backtest.run()
    model_card.run()
    committed = json.loads((ARTIFACTS_DIR / "evidence" / "model_eval.json").read_text(encoding="utf-8"))
    got, want = _evidence(sandbox, "model_eval")["event_metrics"]["B2"], committed["event_metrics"]["B2"]
    # small tolerance: training is deterministic on one platform, not bit-identical across platforms
    assert got["pct_flagged_before_onset"] == pytest.approx(want["pct_flagged_before_onset"], abs=0.05)
    assert len(_evidence(sandbox, "backtest")["by_capacity"]) == 10
    assert _evidence(sandbox, "fairness")["findings"]["sex"]["meets_target"] is False
    assert _evidence(sandbox, "dq")["false_block_rate"] < 0.01
    assert (sandbox / "docs" / "MODEL_CARD.md").read_text(encoding="utf-8").startswith("#")


def test_js_export_writes_model_rules_and_fixtures(sandbox) -> None:
    export_js.run()
    model = json.loads((sandbox / "lib" / "riskjs" / "model.json").read_text(encoding="utf-8"))
    assert model["features"]
    assert (sandbox / "lib" / "rules" / "rules.json").exists()
    assert (sandbox / "lib" / "growth" / "fixtures.json").exists()

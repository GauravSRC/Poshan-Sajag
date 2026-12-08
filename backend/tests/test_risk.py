import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from poshan.features.child_data import ChildData, Measurement
from poshan.features.snapshot import MODEL_FEATURES, MONOTONE
from poshan.growth.zscores import nutrition_status, weight_for_whz
from poshan.risk import calibrate, explain, rules
from poshan.risk.assess import assess
from poshan.risk.evaluate import STEP
from poshan.risk.model import get_model

BACKEND = Path(__file__).resolve().parents[1]
ARTIFACTS = BACKEND / "artifacts"
FRONTEND_LIB = BACKEND.parent / "frontend" / "src" / "lib"
TODAY = date(2026, 12, 8)


# ------------------------------------------------------------------ safety rules
@pytest.mark.parametrize(("whz", "muac", "oedema", "status", "codes"), [
    (-3.2, None, False, "SAM", ["SAM_WHZ"]),
    (-3.0, None, False, "MAM", ["MAM_WHZ"]),          # exactly -3 is moderate
    (-2.0, None, False, "normal", []),                # exactly -2 is not wasted
    (-1.0, 114, False, "SAM", ["SAM_MUAC"]),
    (-1.0, 115, False, "MAM", ["MAM_MUAC"]),
    (-1.0, 125, False, "normal", []),
    (-0.5, None, True, "SAM", ["SAM_OEDEMA"]),
    (None, None, False, None, []),
])
def test_who2023_classification(whz, muac, oedema, status, codes) -> None:
    r = rules.classify(24.0, whz, None, muac, oedema)
    assert r.status == status
    assert r.codes == codes


def test_rules_agree_with_growth_module() -> None:
    rnd = random.Random(7)
    for _ in range(2000):
        whz = rnd.choice([None, round(rnd.uniform(-4.5, 1.0), 2)])
        muac = rnd.choice([None, rnd.randint(100, 150)])
        oedema = rnd.random() < 0.05
        age = rnd.uniform(6, 59.9)
        assert rules.classify(age, whz, None, muac, oedema).status == nutrition_status(whz, muac, oedema, age)


def test_under_six_months_flag() -> None:
    assert rules.classify(4.0, -1.0, -2.3, None, False).tier == "u6"
    assert rules.classify(4.0, -2.4, -1.0, None, False).codes == ["U6_WHZ"]
    assert rules.classify(4.0, -1.0, -1.0, None, False).tier is None
    assert rules.classify(5.9, None, None, None, True).u6_flag


def test_attendance_signal_only_for_meal_age() -> None:
    assert rules.attendance_signal(48, 6)
    assert not rules.attendance_signal(48, 5)
    assert not rules.attendance_signal(20, 10)


def test_rules_file_is_shared_with_the_offline_app() -> None:
    shipped = FRONTEND_LIB / "rules" / "rules.json"
    assert json.loads(shipped.read_text(encoding="utf-8")) == rules.rules()
    ids = [t["id"] for t in rules.rules()["tiers"]]
    assert ids == ["sam", "u6", "check", "mam", "rising", "watch", "ok"]


# ------------------------------------------------------------------ calibration
def test_centred_isotonic_is_monotone_and_bounded() -> None:
    rng = np.random.default_rng(1)
    raw = rng.uniform(0, 1, 5000)
    y = (rng.uniform(0, 1, 5000) < raw ** 2).astype(int)
    cal = calibrate.fit(raw, y)
    assert all(b > a for a, b in zip(cal["x"], cal["x"][1:], strict=False))
    assert all(b >= a for a, b in zip(cal["y"], cal["y"][1:], strict=False))
    assert min(cal["y"]) >= calibrate.P_MIN and max(cal["y"]) <= 1 - calibrate.P_MIN
    assert calibrate.ece(calibrate.apply(cal, raw), y) < 0.03


def test_ece_of_perfect_and_bad_predictions() -> None:
    y = np.array([0, 1] * 50)
    assert calibrate.ece(np.full(100, 0.5), y) == pytest.approx(0.0)
    assert calibrate.ece(np.full(100, 0.9), y) == pytest.approx(0.4)


def test_shipped_model_is_calibrated_on_validation() -> None:
    data = np.load(ARTIFACTS / "model" / "val_set.npz")
    m = get_model()
    assert list(data["features"]) == m.features == MODEL_FEATURES
    p = m.predict(data["X"])
    assert calibrate.ece(p, data["y"]) <= 0.05


# ------------------------------------------------------------------ monotonicity
def test_risk_never_falls_when_a_constrained_signal_worsens() -> None:
    data = np.load(ARTIFACTS / "model" / "val_set.npz")
    X = data["X"][:600]
    m = get_model()
    base = m.predict(X)
    for f, direction in MONOTONE.items():
        j = m.features.index(f)
        X2 = X.copy()
        X2[:, j] += direction * STEP.get(f, 1.0)
        ok = ~np.isnan(X[:, j])
        assert (m.predict(X2)[ok] >= base[ok] - 1e-12).all(), f


def test_evidence_reports_no_monotonicity_violations_and_beats_status_rule() -> None:
    ev = json.loads((ARTIFACTS / "evidence" / "model_eval.json").read_text(encoding="utf-8"))
    assert ev["synthetic"] is True
    assert ev["monotonicity"]["violations"] == 0
    em = ev["event_metrics"]
    assert em["B0"]["pct_flagged_ge30d"] == 0.0
    assert em["B2"]["pct_flagged_ge30d"] > em["B0"]["pct_flagged_ge30d"]
    assert em["B2"]["median_lead_days"] > 0


# ------------------------------------------------------------------ explanations
def test_reason_templates_fill_from_the_record() -> None:
    contrib = {"whz": 1.4, "months_flat": 0.1, "thr_missed_consecutive": 0.36, "sibling_sam": 0.12, "age_months": 0.5}
    feats = {"whz": -1.6, "thr_missed_consecutive": 2.0, "thr_missed_3": 2.0, "sibling_sam": 1.0, "age_months": 13.0}
    ctx = {"months_flat": 3.06, "flat_weight": 8.0, "whz_from": -0.4, "whz_to": -1.6,
           "sibling_relation_hi": "बड़ी बहन", "sibling_relation_en": "elder sister", "sibling_sam_year": 2024}
    reasons = explain.model_reasons(contrib, feats, ctx, "M")
    assert [r.hi for r in reasons] == ["3 माह से वज़न 8.0 किलो पर रुका", "पिछली 2 बार THR नहीं ली",
                                       "बड़ी बहन का 2024 में SAM इलाज हुआ"]
    assert reasons[0].sources == ["Poshan Tracker"]
    assert "FRS" in reasons[1].sources


def test_reasons_skip_negative_and_unphraseable_groups() -> None:
    contrib = {"whz": -0.5, "hcm_attendance_4w": 0.2, "lbw": 0.3}
    reasons = explain.model_reasons(contrib, {"whz": 0.2, "lbw": 0.0, "hcm_attendance_4w": float("nan")}, {}, "F")
    assert reasons == []


def test_hindi_helpers() -> None:
    assert explain.oblique("बड़ा भाई") == "बड़े भाई"
    assert explain.oblique("बड़ी बहन") == "बड़ी बहन"
    assert explain.fmt_z(-1.57) == "−1.6"
    assert explain.came("F") == "आई" and explain.came("M") == "आया"


# ------------------------------------------------------------------ assessment
def _child(whz_series: list[float], dob: date = date(2025, 6, 1), sex: str = "M") -> ChildData:
    cd = ChildData("T-1", "AWC-01", sex, dob)
    for i, w in enumerate(whz_series):
        on = TODAY - timedelta(days=30 * (len(whz_series) - i))
        h = 75.0 + i * 0.8
        wt = weight_for_whz(sex, (on - dob).days, h, w)
        cd.measurements.append(Measurement(f"M{i}", on, round(wt, 2), h, confirmed=True))
    cd.compute_z()
    return cd


def test_sam_is_never_overridden_by_the_model() -> None:
    a = assess(_child([-1.0, -2.2, -3.4]), TODAY, get_model())
    assert a.tier == "sam" and a.risk is None
    assert a.reasons[0].code == "SAM_WHZ"


def test_abstains_with_thin_history() -> None:
    a = assess(_child([-1.8]), TODAY, get_model())
    assert a.tier == "check" and a.abstain == "insufficient_history" and a.risk is None
    assert a.reasons[0].hi == "डेटा कम — दोबारा मापें"


def test_pending_reading_blocks_scoring() -> None:
    cd = _child([-1.0, -1.1, -1.2])
    newest = cd.measurements[-1]
    newest.status, newest.confirmed = "warn", False
    a = assess(cd, TODAY, get_model())
    assert a.tier == "check" and a.abstain == "dq_pending"


def test_kill_switch_uses_rules_only() -> None:
    a = assess(_child([-1.0, -1.4, -1.9]), TODAY, get_model(), use_model=False)
    assert a.tier == "ok" and a.risk is None and not a.ai_used


def test_tier_follows_calibrated_cut_offs() -> None:
    m = get_model()
    a = assess(_child([-0.8, -1.3, -1.9]), TODAY, m)
    assert a.risk is not None and a.ai_used
    expected = "rising" if a.risk >= m.thresholds["rising"] else "watch" if a.risk >= m.thresholds["watch"] else "ok"
    assert a.tier == expected
    assert "risk" not in a.to_dict() and a.to_dict(supervisor=True)["risk"] is not None


# ------------------------------------------------------------------ demo children (synthetic block)
@pytest.fixture(scope="module")
def block():
    from poshan.core.config import get_settings
    from poshan.features.assemble import assemble

    s = get_settings()
    kids, profiles = assemble(s.artifacts_dir / "data", s.artifacts_dir / "linkage", s.demo_today)
    return {k.child_id: k for k in kids}


def test_demo_children_tiers_and_reasons(block) -> None:
    m = get_model()
    got = {cid: assess(block[cid], TODAY, m) for cid in
           ("PS-07-0001", "PS-07-0002", "PS-07-0003", "PS-07-0004", "PS-07-0005", "PS-15-0001")}
    assert got["PS-07-0001"].tier == "sam"
    aarav = got["PS-07-0002"]
    assert aarav.tier == "rising"
    assert [r.hi for r in aarav.reasons] == ["3 माह से वज़न 8.0 किलो पर रुका", "पिछली 2 बार THR नहीं ली",
                                             "बड़ी बहन का 2024 में SAM इलाज हुआ"]
    assert max(("thr", "flat"), key=lambda k: aarav.drivers[k]) == "thr"
    sana = got["PS-07-0003"]
    assert sana.tier == "rising" and sana.signals["illness_days"] <= 14
    assert any(r.group == "illness" for r in sana.reasons)
    assert got["PS-07-0004"].tier == "watch" and "attendance" in got["PS-07-0004"].attention
    assert got["PS-07-0005"].tier == "ok"
    assert got["PS-15-0001"].tier == "sam"


def test_aarav_tops_the_rising_list_at_the_demo_centre(block) -> None:
    m = get_model()
    rising = sorted(((assess(cd, TODAY, m), cid) for cid, cd in block.items() if cd.awc == "AWC-07"),
                    key=lambda t: -(t[0].risk or 0))
    rising = [cid for a, cid in rising if a.tier == "rising"]
    assert rising[:2] == ["PS-07-0002", "PS-07-0003"]

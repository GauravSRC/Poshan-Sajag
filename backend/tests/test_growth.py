from datetime import date

import anthro
import pytest

from poshan.growth.velocity import Point, flat_weight_span, slope_per_30d, velocity_ratio
from poshan.growth.zscores import (
    nutrition_status,
    stature_for_haz,
    value_at_z,
    weight_for_whz,
    zscores,
)


def test_who_reference_medians_hand_checked() -> None:
    # WHO 2006 published medians at birth.
    assert value_at_z("wfa", "M", 0, 0) == pytest.approx(3.3464, abs=1e-4)
    assert value_at_z("wfa", "F", 0, 0) == pytest.approx(3.2322, abs=1e-4)
    assert value_at_z("lhfa", "M", 0, 0) == pytest.approx(49.8842, abs=1e-4)
    assert value_at_z("lhfa", "F", 0, 0) == pytest.approx(49.1477, abs=1e-4)


def test_zscores_match_anthro_package() -> None:
    dob, on = date(2025, 3, 10), date(2026, 5, 20)
    ours = zscores("F", dob, on, weight_kg=8.1, height_cm=74.2, muac_mm=128)
    ref = anthro.compute({"sex": "F", "age_days": (on - dob).days, "weight_kg": 8.1, "height_cm": 74.2, "muac_mm": 128})
    assert ours.waz == pytest.approx(ref["z_wfa"], abs=1e-3)
    assert ours.haz == pytest.approx(ref["z_lhfa"], abs=1e-3)
    assert ours.whz == pytest.approx(ref["z_wflh"], abs=1e-3)
    assert ours.muacz == pytest.approx(ref["z_acfa"], abs=1e-3)


@pytest.mark.parametrize("z", [-4.5, -3.2, -2.0, 0.0, 1.5, 3.4])
def test_lms_inverse_round_trips_including_sd23_region(z: float) -> None:
    dob, on = date(2025, 1, 1), date(2026, 3, 1)
    age = (on - dob).days
    stature = round(stature_for_haz("M", age, -1.0), 1)
    w = weight_for_whz("M", age, stature, z)
    assert w is not None
    assert zscores("M", dob, on, weight_kg=w, height_cm=stature).whz == pytest.approx(z, abs=2e-3)


def test_who_flags_follow_cutoffs() -> None:
    z = zscores("M", date(2025, 1, 1), date(2026, 1, 1), weight_kg=3.0, height_cm=75.0)
    assert z.whz is not None and z.whz < -5
    assert z.flags["whz"] is True
    ok = zscores("M", date(2025, 1, 1), date(2026, 1, 1), weight_kg=9.5, height_cm=75.0)
    assert not ok.any_flag


def test_no_zscores_beyond_who_2006_range() -> None:
    z = zscores("F", date(2020, 1, 1), date(2026, 1, 15), weight_kg=17, height_cm=110)
    assert z.whz is None and z.waz is None


@pytest.mark.parametrize(
    "whz,muac,oedema,age,expected",
    [
        (-3.2, None, False, 20, "SAM"),
        (-1.0, 112, False, 20, "SAM"),
        (0.0, None, True, 20, "SAM"),
        (-2.5, None, False, 20, "MAM"),
        (-1.0, 120, False, 20, "MAM"),
        (-1.9, 130, False, 20, "normal"),
        (None, None, False, 20, None),
        (-1.0, 110, False, 3, "normal"),  # MUAC cut-offs apply from 6 months
    ],
)
def test_who_2023_wasting_definitions(whz, muac, oedema, age, expected) -> None:
    assert nutrition_status(whz, muac, oedema, age) == expected


def test_flat_weight_span_and_slope() -> None:
    pts = [Point(date(2026, 7, 8), 7.8), Point(date(2026, 8, 8), 8.0), Point(date(2026, 9, 8), 8.0),
           Point(date(2026, 10, 8), 8.0), Point(date(2026, 11, 9), 8.0)]
    months, w = flat_weight_span(pts)
    assert w == 8.0 and 3.0 <= months <= 3.1
    assert slope_per_30d([(date(2026, 1, 1), -1.0), (date(2026, 1, 31), -1.5)]) == pytest.approx(-0.5)
    assert slope_per_30d([(date(2026, 1, 1), -1.0)]) is None


def test_velocity_ratio_flags_faltering() -> None:
    dob = date(2025, 11, 5)
    pts = [Point(date(2026, 8, 8), 8.0, waz=-0.6), Point(date(2026, 11, 9), 8.0, waz=-1.3)]
    r = velocity_ratio("M", dob, pts)
    assert r is not None and r <= 0.05

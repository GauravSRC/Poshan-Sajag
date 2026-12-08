from datetime import date

from poshan.dq.guard import PriorReading, Reading, check
from poshan.dq.heaping import centre_dq, ends_in_0_or_5, heaping_share
from poshan.dq.history import screen

TODAY = date(2026, 12, 8)
DOB = date(2026, 3, 1)
HIST = [PriorReading(date(2026, 11, 9), 8.4, 70.0)]


def test_kabir_weight_drop_asks_for_reweigh_with_exact_message() -> None:
    r = check("M", DOB, Reading(TODAY, 7.2, 71.0), HIST, TODAY)
    assert r.status == "warn"
    assert r.codes == ["DQ_WEIGHT_DROP"]
    assert r.issues[0].message("hi") == "पिछले महीने 8.4 किलो था — 1.2 किलो कम। कृपया दोबारा तौलें।"


def test_corrected_weight_passes() -> None:
    r = check("M", DOB, Reading(TODAY, 8.5, 71.0), HIST, TODAY)
    assert r.status == "ok" and r.issues == []


def test_weight_jump_warns() -> None:
    r = check("M", DOB, Reading(TODAY, 9.9, 71.0), HIST, TODAY)
    assert "DQ_WEIGHT_JUMP" in r.codes and r.status == "warn"


def test_unit_slip_blocks_and_suggests_correction() -> None:
    r = check("M", DOB, Reading(TODAY, 72, 71.0), HIST, TODAY)
    assert r.status == "block"
    assert r.suggested == {"weight_kg": 7.2}
    assert "7.2" in r.issues[0].message("hi")


def test_future_date_and_before_dob_block() -> None:
    assert check("M", DOB, Reading(date(2026, 12, 9), 8.5, 71.0), HIST, TODAY).status == "block"
    r = check("M", DOB, Reading(date(2026, 2, 1), 3.0, 50.0), [], TODAY)
    assert "DQ_BEFORE_DOB" in r.codes


def test_age_over_72_months_blocks() -> None:
    r = check("F", date(2020, 1, 1), Reading(TODAY, 18.0, 110.0), [], TODAY)
    assert "DQ_AGE_GT_72" in r.codes and r.status == "block"


def test_length_decrease_warns() -> None:
    r = check("M", DOB, Reading(TODAY, 8.6, 67.5), HIST, TODAY)
    assert "DQ_LENGTH_DECREASE" in r.codes


def test_implausible_sam_reading_is_kept_as_confirm_today() -> None:
    r = check("M", DOB, Reading(TODAY, 4.0, 71.0), HIST, TODAY)
    assert r.status == "block"
    assert r.would_be_sam and r.confirm_today
    assert "DQ_CONFIRM_SAM" in r.codes


def test_plausible_sam_reading_is_not_downgraded() -> None:
    r = check("F", date(2024, 12, 2), Reading(TODAY, 7.7, 79.7, 112), [PriorReading(date(2026, 11, 9), 8.2, 79.7)], TODAY)
    assert r.would_be_sam
    assert r.status == "ok" and not r.confirm_today


def test_heaping_share_and_centre_score() -> None:
    assert ends_in_0_or_5(8.0) and ends_in_0_or_5(7.5) and not ends_in_0_or_5(7.2)
    heaped = [8.0, 7.5, 9.0, 6.5, 7.0] * 10
    assert heaping_share(heaped) == 1.0
    c = centre_dq([(w, 70.0, "ok") for w in heaped])
    assert c.heaping_flag and c.score < 70
    normal = [7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 8.0] * 3
    c2 = centre_dq([(w, 70.0, "ok") for w in normal])
    assert not c2.heaping_flag and c2.score == 100.0


def test_screen_marks_superseded_remeasure() -> None:
    rs = [Reading(date(2026, 10, 8), 8.1, 69.0), Reading(date(2026, 11, 9), 84.0, 70.0), Reading(date(2026, 11, 10), 8.4, 70.1)]
    out = screen("M", DOB, rs, TODAY)
    assert [s.valid for s in out] == [True, False, True]


def test_normal_infant_growth_is_not_a_jump() -> None:
    # a 1-month-old gaining ~0.9 kg in a month is normal (+20%), not a data-quality problem
    dob = date(2026, 10, 1)
    hist = [PriorReading(date(2026, 11, 2), 4.4, 54.5)]
    r = check("F", dob, Reading(date(2026, 12, 3), 5.3, 57.5), hist, date(2026, 12, 8))
    assert "DQ_WEIGHT_JUMP" not in r.codes

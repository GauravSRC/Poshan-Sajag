"""Decision table, priority resolution, planner, follow-up state machine and escalation timers."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from poshan.actions import engine, escalation, followups, planner
from poshan.core.clock import FixedClock, set_clock
from poshan.core.db import Base
from poshan.core.models import Action, AuditLog, Child, Escalation, Handoff, MeasurementRow
from poshan.features.child_data import ChildData, Measurement
from poshan.growth.zscores import ZScores
from poshan.risk.assess import Assessment

TODAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 9, 0)


def _cd(events=None, oedema=False, hcm=None, cid="C-1", awc="AWC-01") -> ChildData:
    cd = ChildData(cid, awc, "F", date(2024, 12, 1))
    z = ZScores(737, 24.2, -3.1, -1.5, -3.2, None, {})
    cd.measurements = [Measurement("M1", TODAY, 7.7, 80.0, oedema=oedema, z=z)]
    cd.events = events or []
    if hcm:
        cd.hcm_dates, cd.hcm_present = hcm
    return cd


def _a(tier, cid="C-1", **kw) -> Assessment:
    a = Assessment(cid, TODAY, tier, latest={"date": TODAY.isoformat()})
    for k, v in kw.items():
        setattr(a, k, v)
    return a


# ------------------------------------------------------------------ one test per rule
def test_sam_with_failed_appetite_test_is_referred_today() -> None:
    cd = _cd(events=[{"type": "appetite_test", "date": "2026-12-08", "result": "failed"}])
    d = engine.resolve(cd, _a("sam"))
    assert d.rule_id == "R-SAM-COMP" and d.rule["due_days"] == 0 and d.rule["with"] == "ANM"
    assert d.rule["text"]["hi"] == "आज ही NRC भेजें; ज़रूरत हो तो 108 बुलाएँ"


def test_sam_with_oedema_or_complication_is_referred() -> None:
    assert engine.resolve(_cd(oedema=True), _a("sam")).rule_id == "R-SAM-COMP"
    cd = _cd(events=[{"type": "medical_complication", "date": "2026-12-07"}])
    assert engine.resolve(cd, _a("sam")).rule_id == "R-SAM-COMP"


def test_sam_without_appetite_test_asks_for_one() -> None:
    d = engine.resolve(_cd(), _a("sam"))
    assert d.rule_id == "R-SAM-APPETITE" and d.rule["text"]["hi"] == "आज भूख परीक्षण करें और ANM को बताएँ"
    old = _cd(events=[{"type": "appetite_test", "date": "2026-11-01", "result": "passed"}])
    assert engine.resolve(old, _a("sam")).rule_id == "R-SAM-APPETITE"   # a month-old test does not count


def test_sam_passed_appetite_starts_community_management() -> None:
    cd = _cd(events=[{"type": "appetite_test", "date": "2026-12-07", "result": "passed"}])
    d = engine.resolve(cd, _a("sam"))
    assert d.rule_id == "R-SAM-PASS" and d.rule["due_days"] == 2 and d.rule["with"] == "ANM/MO"


def test_infant_under_six_months_is_seen_today() -> None:
    d = engine.resolve(_cd(), _a("u6"))
    assert d.rule_id == "R-U6" and d.rule["due_days"] == 0


def test_dq_pending_reading_asks_for_remeasure() -> None:
    cd = _cd()
    cd.measurements.append(Measurement("M2", TODAY, 6.0, 80.0, status="warn"))
    d = engine.resolve(cd, _a("check", abstain="dq_pending"))
    assert d.rule_id == "R-DQ" and d.trigger_key == "R-DQ:M2" and d.params["urgent"] and d.due_days == 0
    old = _cd()
    old.measurements = [Measurement("M0", TODAY - timedelta(days=30), 6.0, 80.0, status="warn")]
    d2 = engine.resolve(old, _a("check", abstain="dq_pending"))
    assert not d2.params["urgent"] and d2.due_days == engine.DQ_NEXT_VISIT_DAYS


def test_mam_enrols_in_mam_care() -> None:
    d = engine.resolve(_cd(), _a("mam"))
    assert d.rule_id == "R-MAM" and d.rule["due_days"] == 7 and d.rule["followup_days"] == 15


@pytest.mark.parametrize(("signals", "drivers", "attention", "expected"), [
    ({"thr_missed_3": 2}, {"thr": 0.4}, [], "R-RISE-THR"),
    ({"illness_days": 5}, {"illness": 0.9}, [], "R-RISE-ILL"),
    ({"months_flat": 2.5}, {"flat": 0.3}, [], "R-RISE-FLAT"),
    ({}, {}, ["attendance"], "R-RISE-ATT"),
    ({"illness_days": 30}, {"illness": 0.9}, [], "R-RISE-GEN"),   # illness too old for ORS-zinc
    ({}, {}, [], "R-RISE-GEN"),
])
def test_rising_rules(signals, drivers, attention, expected) -> None:
    d = engine.resolve(_cd(), _a("rising", signals=signals, drivers=drivers, attention=attention, ai_used=True,
                                 risk=0.4))
    assert d.rule_id == expected and d.ai_driven


def test_attendance_watch_gets_a_family_check_without_the_model() -> None:
    hcm = ([TODAY - timedelta(days=i) for i in range(10, 0, -1)], [True, True] + [False] * 8)
    d = engine.resolve(_cd(hcm=hcm), _a("watch", attention=["attendance"], signals={"absent_streak": 8}))
    assert d.rule_id == "R-RISE-ATT" and not d.ai_driven
    assert d.rule["text"]["hi"] == "परिवार से हाल पूछें (बीमारी/पलायन)"


def test_on_track_child_has_only_routine_monitoring() -> None:
    a = _a("ok")
    assert engine.resolve(_cd(), a) is None
    assert engine.virtual_routine(a)["text_hi"] == "मासिक वृद्धि निगरानी"


def test_every_rule_cites_a_source_and_has_hindi_text() -> None:
    t = engine.table()
    ids = {r["id"] for r in t["rules"]}
    assert {"R-SAM-COMP", "R-SAM-APPETITE", "R-SAM-PASS", "R-U6", "R-MAM", "R-DQ", "R-RISE-THR", "R-RISE-ILL",
            "R-RISE-FLAT", "R-RISE-ATT", "R-RISE-GEN", "R-OK"} <= ids
    for r in t["rules"]:
        assert r["text"]["hi"] and r["text"]["en"] and r["source"]
        assert all(s in t["sources"] for s in r["source"])


# ------------------------------------------------------------------ priority resolution
def test_largest_shap_driver_wins_and_others_are_queued() -> None:
    a = _a("rising", signals={"thr_missed_3": 3, "months_flat": 3.0}, drivers={"thr": 0.2, "flat": 0.6},
           ai_used=True, risk=0.5)
    d = engine.resolve(_cd(), a)
    assert d.rule_id == "R-RISE-FLAT" and d.queued == ["R-RISE-THR"]


def test_safety_beats_everything_and_attendance_is_queued() -> None:
    d = engine.resolve(_cd(), _a("sam", attention=["attendance"]))
    assert d.rule_id == "R-SAM-APPETITE" and d.queued == ["R-RISE-ATT"]
    order = [engine.rule(r)["priority"] for r in ("R-SAM-COMP", "R-U6", "R-DQ", "R-MAM", "R-RISE-THR", "R-OK")]
    assert order == sorted(order)


# ------------------------------------------------------------------ database helpers
@pytest.fixture()
def db():
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    with Session(eng) as s:
        yield s
    set_clock(None)


def _child_row(db, cid="C-1", awc="AWC-01") -> None:
    db.add(Child(id=cid, awc=awc, sex="F", dob=date(2024, 12, 1), identity_enc="x", household={}, sources={},
                 thr=[], illness=[], vaccines=[], hcm={}, events=[], data_version=1))


def test_reconcile_creates_once_supersedes_lower_priority_and_queues_lower() -> None:
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng)
    with Session(eng) as db:
        _child_row(db)
        cd = _cd()
        rising = _a("rising", signals={"thr_missed_3": 2}, drivers={"thr": 0.3}, ai_used=True, risk=0.3)
        act = engine.reconcile(db, cd, "SEC-3", rising, NOW, "system")
        assert act.rule_id == "R-RISE-THR"
        assert engine.reconcile(db, cd, "SEC-3", rising, NOW, "system").id == act.id      # same trigger: no new row
        sam = engine.reconcile(db, cd, "SEC-3", _a("sam"), NOW, "system")
        assert sam.rule_id == "R-SAM-APPETITE" and db.get(Action, act.id).status == "superseded"
        assert db.scalars(select(Handoff).where(Handoff.action_id == sam.id)).first().kind == "appetite_test"
        kept = engine.reconcile(db, cd, "SEC-3", _a("mam"), NOW, "system")   # lower priority: queued as next
        assert kept.id == sam.id and "R-MAM" in kept.queued
        db.commit()  # audit rows are written with the transaction
        assert db.scalars(select(AuditLog).where(AuditLog.entity == "action")).first() is not None


def test_kill_switch_never_closes_an_ai_driven_action(db) -> None:
    _child_row(db)
    cd = _cd()
    rising = _a("rising", signals={"thr_missed_3": 2}, drivers={"thr": 0.3}, ai_used=True, risk=0.3)
    act = engine.reconcile(db, cd, "SEC-3", rising, NOW, "system")
    assert engine.reconcile(db, cd, "SEC-3", _a("ok"), NOW, "system", ai_on=False).id == act.id
    assert act.status == "pending"
    assert engine.reconcile(db, cd, "SEC-3", _a("ok"), NOW, "system", ai_on=True) is None
    assert act.status == "closed"


# ------------------------------------------------------------------ planner
def _act(cid, rule_id, due, ai=False, risk=None, aid=None) -> Action:
    return Action(id=aid, child_id=cid, awc="AWC-01", rule_id=rule_id, trigger_key=f"{rule_id}:{cid}", status="pending",
                  due=due, created_at=NOW, ai_driven=ai, risk=risk, tier="x", params={}, queued=[], history=[], misses=0)


def _as(cid, tier, risk=None) -> Assessment:
    return Assessment(cid, TODAY, tier, risk=risk, latest={"date": "2026-11-09"})


def test_planner_order_and_capacity() -> None:
    acts = [_act("r1", "R-RISE-THR", TODAY + timedelta(days=3), ai=True, risk=0.3),
            _act("r2", "R-RISE-GEN", TODAY + timedelta(days=3), ai=True, risk=0.6),
            _act("m1", "R-MAM", TODAY + timedelta(days=7)),
            _act("o1", "R-RISE-FLAT", TODAY - timedelta(days=2), ai=True, risk=0.2),
            _act("d1", "R-DQ", TODAY),
            _act("s1", "R-SAM-COMP", TODAY),
            _act("far", "R-MAM", TODAY + timedelta(days=20))]
    ass = {"r1": _as("r1", "rising", 0.3), "r2": _as("r2", "rising", 0.6), "m1": _as("m1", "mam"),
           "o1": _as("o1", "rising", 0.2), "d1": _as("d1", "check"), "s1": _as("s1", "sam"), "far": _as("far", "mam")}
    top, rest = planner.plan(acts, ass, TODAY, ai_on=True, k=5)
    assert [i.action.child_id for i in top] == ["s1", "d1", "o1", "m1", "r2"]
    assert [i.cls for i in top] == ["safety", "dq", "overdue", "mam", "rising"]
    assert [i.action.child_id for i in rest] == ["r1"]          # "far" is beyond the 7-day look-ahead
    top3, _ = planner.plan(acts, ass, TODAY, ai_on=True, k=3)
    assert len(top3) == 3


def test_planner_kill_switch_uses_rules_and_overdue_only() -> None:
    acts = [_act("r2", "R-RISE-GEN", TODAY + timedelta(days=3), ai=True, risk=0.6),
            _act("o1", "R-RISE-FLAT", TODAY - timedelta(days=2), ai=True, risk=0.2),
            _act("o2", "R-FU", TODAY - timedelta(days=1)),
            _act("m1", "R-MAM", TODAY + timedelta(days=7)),
            _act("s1", "R-SAM-COMP", TODAY)]
    ass = {a.child_id: _as(a.child_id, "rising", 0.5) for a in acts}
    top, _ = planner.plan(acts, ass, TODAY, ai_on=False, k=5)
    assert [i.action.child_id for i in top] == ["s1", "o2", "m1"]
    assert planner.KILL_SWITCH_BANNER["hi"]


def test_overdue_sorted_by_risk_times_urgency() -> None:
    acts = [_act("a", "R-RISE-THR", TODAY - timedelta(days=2), ai=True), _act("b", "R-RISE-ILL", TODAY - timedelta(days=2), ai=True)]
    ass = {"a": _as("a", "rising", 0.47), "b": _as("b", "rising", 0.36)}
    assert [i.action.child_id for i in planner.rank(acts, ass, TODAY, True)] == ["a", "b"]


# ------------------------------------------------------------------ follow-ups and escalation (fake clock)
def test_done_schedules_reweigh_and_completes_handoff(db) -> None:
    _child_row(db)
    cd = _cd(events=[{"type": "appetite_test", "date": "2026-12-08", "result": "failed"}])
    act = engine.reconcile(db, cd, "SEC-3", _a("sam"), NOW, "system")
    fu = followups.complete(db, act, "SEC-3", NOW + timedelta(hours=3), "aww-01", "aww")
    assert act.status == "done" and fu.rule_id == "R-FU" and fu.due == TODAY + timedelta(days=14)
    assert db.scalars(select(Handoff).where(Handoff.action_id == act.id)).first().status == "completed"
    assert [h["event"] for h in act.history] == ["created", "done"]
    with pytest.raises(followups.TransitionError):
        followups.complete(db, act, "SEC-3", NOW, "aww-01", "aww")


def test_two_misses_reschedule_and_escalate_to_supervisor(db) -> None:
    _child_row(db)
    rising = _a("rising", signals={"thr_missed_3": 2}, drivers={"thr": 0.3}, ai_used=True, risk=0.3)
    act = engine.reconcile(db, _cd(), "SEC-3", rising, NOW, "system")
    due0 = act.due
    followups.not_done(db, act, "SEC-3", "away", NOW, "aww-01", "aww")
    assert act.status == "pending" and act.due == due0 + timedelta(days=2) and act.misses == 1
    assert db.scalars(select(Escalation)).first() is None
    followups.not_done(db, act, "SEC-3", "sick", NOW + timedelta(days=3), "aww-01", "aww")
    esc = db.scalars(select(Escalation)).one()
    assert esc.kind == "MISSED_TWICE" and esc.to_roles == ["supervisor"] and esc.sector == "SEC-3"
    with pytest.raises(followups.TransitionError):
        followups.not_done(db, act, "SEC-3", "bogus", NOW, "aww-01", "aww")


def test_sam_referral_escalates_after_48_hours(db) -> None:
    clock = FixedClock(NOW)
    set_clock(clock)
    _child_row(db, "C-9", "AWC-15")
    cd = _cd(events=[{"type": "appetite_test", "date": "2026-12-08", "result": "failed"}], cid="C-9", awc="AWC-15")
    act = engine.reconcile(db, cd, "SEC-4", _a("sam", cid="C-9"), clock.now(), "system")
    escalation.reset_throttle()
    clock.advance(hours=47, minutes=59)
    assert escalation.sweep(db, clock.now(), {"AWC-15": "SEC-4"}, force=True) == 0
    clock.advance(minutes=1)
    assert escalation.sweep(db, clock.now(), {"AWC-15": "SEC-4"}, force=True) == 1
    esc = db.scalars(select(Escalation)).one()
    assert esc.kind == "SAM_REFERRAL_48H" and esc.to_roles == ["cdpo", "anm"] and esc.action_id == act.id
    assert esc.detail["ekavach_handoff"]["stub"] is True
    clock.advance(hours=5)
    assert escalation.sweep(db, clock.now(), {"AWC-15": "SEC-4"}, force=True) == 0   # idempotent


def test_sweep_is_throttled(db) -> None:
    escalation.reset_throttle()
    escalation.sweep(db, NOW, {})
    assert escalation._last_sweep == NOW
    escalation.sweep(db, NOW + timedelta(seconds=30), {})
    assert escalation._last_sweep == NOW


def test_mam_without_gain_over_two_cycles_escalates(db) -> None:
    _child_row(db, "C-5")
    for i, (on, w, whz) in enumerate([(date(2026, 10, 8), 9.0, -2.4), (date(2026, 11, 9), 8.9, -2.6),
                                      (date(2026, 12, 8), 8.9, -2.7)]):
        db.add(MeasurementRow(id=f"X{i}", child_id="C-5", on=on, weight_kg=w, height_cm=80.0, status="ok", codes=[],
                              z={"whz": whz}))
    cd = _cd(cid="C-5")
    act = engine.reconcile(db, cd, "SEC-3", _a("mam", cid="C-5"), NOW, "system")
    escalation.reset_throttle()
    assert escalation.sweep(db, NOW, {"AWC-01": "SEC-3"}, force=True) == 1
    esc = db.scalars(select(Escalation)).one()
    assert esc.kind == "MAM_NO_GAIN" and esc.to_roles == ["supervisor", "anm"] and esc.action_id == act.id

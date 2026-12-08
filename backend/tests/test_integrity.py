"""Integrity signals: each rule, detection of the planted synthetic patterns, scope and the review flow."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from poshan.api.main import app
from poshan.core import ratelimit
from poshan.integrity import signals
from poshan.integrity.evaluate import evaluate
from poshan.integrity.signals import CentreData, Ration, Reading

V1 = "/api/v1"
NOW = datetime(2026, 12, 8, 10, 0)
TODAY = NOW.date()


def reading(i: int, child: str = "c1", w: float | None = 8.3, on: date = TODAY, **kw: object) -> Reading:
    base: dict[str, object] = dict(mid=f"m{i}", child_id=child, on=on, weight_kg=w, muac_mm=None, status="ok",
                                   confirmed=False, corrects=None, whz=None, created_at=None)
    return Reading(**{**base, **kw})  # type: ignore[arg-type]


def codes(c: CentreData) -> set[str]:
    return {f.code for f in signals.centre_flags(c, NOW)}


def test_a_clean_centre_raises_nothing() -> None:
    rows = [reading(i, f"c{i}", 7.0 + (i % 10) / 10) for i in range(40)]
    assert codes(CentreData("A", [r.child_id for r in rows], rows, [Ration("2026-11", 40, 38, 37)])) == set()


def test_rounded_and_repeated_weights() -> None:
    rows = [reading(i, f"c{i % 20}", 8.0 if i % 2 else 8.5, TODAY - timedelta(days=i % 90)) for i in range(60)]
    rows += [reading(100 + i, f"d{i // 2}", 9.0, TODAY - timedelta(days=30 * (i % 2))) for i in range(80)]
    found = codes(CentreData("A", [r.child_id for r in rows], rows))
    assert {"HEAPING", "IDENTICAL"} <= found


def test_burst_backdated_odd_hours_and_overrides() -> None:
    at = datetime(2026, 12, 7, 23, 0)
    rows = [reading(i, f"c{i}", 7.1, TODAY - timedelta(days=40), created_at=at + timedelta(seconds=5 * i),
                    status="warn", confirmed=True) for i in range(12)]
    found = codes(CentreData("A", [], rows))
    assert {"BURST", "BACKDATED", "ODD_HOURS", "DQ_OVERRIDE"} <= found


def test_severe_status_removed_by_a_same_day_correction() -> None:
    old = reading(1, w=6.0, whz=-3.4)
    new = reading(2, w=7.4, whz=-1.8, corrects="m1")
    flags = signals.centre_flags(CentreData("A", ["c1"], [old, new]), NOW)
    assert [f.code for f in flags] == ["SAM_CLEARED"] and flags[0].severity == "high"
    still = reading(3, w=6.1, whz=-3.2, corrects="m1")
    assert codes(CentreData("A", ["c1"], [old, still])) == set()


def test_ration_unmeasured_and_referrals() -> None:
    c = CentreData("A", ["c1", "c2"], [reading(1)], [Ration("2026-11", 20, 26, 12)],
                   [("c1", NOW - timedelta(days=9))])
    assert codes(c) == {"RATION", "UNMEASURED", "REFERRAL_OPEN"}


def test_every_flag_has_hindi_english_and_evidence() -> None:
    c = CentreData("A", ["c1", "c2"], [reading(1)], [Ration("2026-11", 20, 26, 12)])
    for f in signals.centre_flags(c, NOW):
        assert f.title_hi and f.title_en and f.detail_hi and f.detail_en and f.evidence


@pytest.fixture(scope="module")
def client():  # type: ignore[no-untyped-def]
    ratelimit.reset()
    with TestClient(app) as c:
        yield c


def _h(c: TestClient, user: str) -> dict[str, str]:
    t = c.post(f"{V1}/auth/demo-login", json={"user_id": user, "pin": "1234"}).json()["access_token"]
    return {"Authorization": f"Bearer {t}"}


def test_planted_synthetic_patterns_are_detected(client) -> None:  # type: ignore[no-untyped-def]
    out = evaluate()
    assert out["synthetic"] and out["recall"] == 1.0 and out["precision"] == 1.0, out["flagged_high"]


def test_scope_review_and_explanation_flow(client) -> None:  # type: ignore[no-untyped-def]
    sectors = {u: client.get(f"{V1}/integrity", headers=_h(client, u)).json() for u in ("sup-sec3", "sup-sec4")}
    cdpo = client.get(f"{V1}/integrity", headers=_h(client, "cdpo")).json()
    assert {"AWC-12:RATION", "AWC-18:BURST"} <= {f["key"] for f in cdpo["flags"]}
    owner = next(u for u, d in sectors.items() if any(f["key"] == "AWC-12:RATION" for f in d["flags"]))
    other = "sup-sec4" if owner == "sup-sec3" else "sup-sec3"
    url = f"{V1}/integrity/flags/AWC-12/RATION"
    assert client.post(url, json={"status": "field_visit"}, headers=_h(client, other)).status_code == 403

    aww = _h(client, "aww-12")
    mine = client.get(f"{V1}/integrity", headers=aww).json()
    assert {f["awc"] for f in mine["flags"]} == {"AWC-12"} and "आरोप नहीं" in mine["checked"]["hi"]
    assert client.post(url, json={"status": "confirmed"}, headers=aww).status_code == 403
    assert client.post(url, json={"status": "explanation", "note": "स्टॉक देर से आया"}, headers=aww).status_code == 200

    sup = _h(client, owner)
    assert client.post(url, json={"status": "explained"}, headers=sup).status_code == 422
    done = client.post(url, json={"status": "field_visit"}, headers=sup).json()
    assert [e["status"] for e in done["history"]] == ["explanation", "field_visit"]
    flag = next(f for f in client.get(f"{V1}/integrity", headers=sup).json()["flags"] if f["key"] == "AWC-12:RATION")
    assert flag["status"] == "field_visit"
    assert client.get(f"{V1}/integrity", headers=_h(client, "admin")).status_code == 403


def test_spot_check_keeps_both_values(client) -> None:  # type: ignore[no-untyped-def]
    sup = _h(client, "sup-sec3")
    listing = client.get(f"{V1}/integrity/spot-check/AWC-07", headers=sup)
    if listing.status_code == 403:
        sup = _h(client, "sup-sec4")
        listing = client.get(f"{V1}/integrity/spot-check/AWC-07", headers=sup)
    body = listing.json()
    assert len(body["children"]) == 5 and body["agreement"] is None
    cid = body["children"][0]["child_id"]
    first = client.post(f"{V1}/integrity/spot-check/{cid}", json={"weight_kg": 9.0}, headers=sup).json()
    assert first["supervisor_kg"] == 9.0 and first["worker_kg"] is not None
    again = client.get(f"{V1}/integrity/spot-check/AWC-07", headers=sup).json()
    assert again["compared"] == 1 and again["agreement"] in (0.0, 1.0)

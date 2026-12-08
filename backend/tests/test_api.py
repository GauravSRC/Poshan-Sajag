"""API contract tests against a freshly seeded temporary database (see conftest.py)."""

import pytest
from fastapi.testclient import TestClient

from poshan.api.main import app

V1 = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        r = c.post(f"{V1}/admin/demo-reset", headers=_h(c, "admin"))
        assert r.status_code == 200
        yield c


def _h(c: TestClient, user: str, purpose: str | None = None) -> dict[str, str]:
    r = c.post(f"{V1}/auth/demo-login", json={"user_id": user, "pin": "1234"})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    if purpose:
        h["X-Purpose"] = purpose
    return h


# ------------------------------------------------------------------ auth and ops
def test_openapi_and_ops(client) -> None:
    spec = client.get("/openapi.json").json()
    for path in ("/api/v1/awc/{awc}/today", "/api/v1/children/{child_id}", "/api/v1/sync",
                 "/api/v1/escalations/{esc_id}/ack", "/api/v1/admin/flags"):
        assert path in spec["paths"]
    assert client.get("/ready").json()["ready"] is True
    m = client.get("/metrics").json()
    assert m["model_version"] and m["rss_mb"]


def test_hot_path_never_imports_pipeline_libraries(client) -> None:
    """Boot the API in a fresh process, serve the worker journey, check no pipeline library was imported."""
    import subprocess
    import sys
    import textwrap

    code = textwrap.dedent("""
        import sys
        from fastapi.testclient import TestClient
        from poshan.api.main import app

        def login(c, user):
            t = c.post("/api/v1/auth/demo-login", json={"user_id": user, "pin": "1234"}).json()["access_token"]
            return {"Authorization": "Bearer " + t}

        with TestClient(app) as c:
            h = login(c, "aww-07")
            assert c.get("/api/v1/awc/AWC-07/today", headers=h).status_code == 200
            assert c.get("/api/v1/children/PS-07-0002", headers=h).status_code == 200
            assert c.get("/api/v1/sectors/SEC-3/dashboard", headers=login(c, "sup-sec3")).status_code == 200
        heavy = ("pandas", "sklearn", "splink", "duckdb", "pyarrow", "matplotlib", "shap")
        print("HEAVY", [m for m in heavy if m in sys.modules])
    """)
    from pathlib import Path

    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180,
                         cwd=Path(__file__).resolve().parents[1])
    assert out.returncode == 0, out.stderr[-2000:]
    assert "HEAVY []" in out.stdout


def test_login_and_demo_users(client) -> None:
    users = client.get(f"{V1}/auth/demo-users").json()
    assert users["banner"]["en"] == "Demo environment · synthetic data"
    assert users["users"][0]["featured"]
    assert {"aww-07", "sup-sec3", "sup-sec4", "cdpo", "anm-sec4", "admin"} <= {u["id"] for u in users["users"]}
    assert client.post(f"{V1}/auth/demo-login", json={"user_id": "aww-07", "pin": "0000"}).status_code == 401
    me = client.get(f"{V1}/me", headers=_h(client, "aww-07")).json()
    assert me["name_hi"] == "सुनीता" and me["awcs"] == ["AWC-07"]
    assert client.get(f"{V1}/me").status_code == 401
    assert client.get(f"{V1}/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_request_size_limit(client) -> None:
    r = client.post(f"{V1}/sync", content=b"x" * 10, headers={"content-length": "999999999"})
    assert r.status_code == 413


# ------------------------------------------------------------------ RBAC
def test_worker_gets_403_outside_her_centre(client) -> None:
    h = _h(client, "aww-07")
    assert client.get(f"{V1}/children/PS-07-0002", headers=h).status_code == 200
    assert client.get(f"{V1}/children/PS-15-0001", headers=h).status_code == 403
    assert client.get(f"{V1}/awc/AWC-15/today", headers=h).status_code == 403
    assert client.post(f"{V1}/children/PS-15-0001/measurements", json={"weight_kg": 7.0}, headers=h).status_code == 403
    assert client.get(f"{V1}/followups?awc=AWC-15", headers=h).status_code == 403
    assert client.get(f"{V1}/children/PS-99-9999", headers=h).status_code == 404


def test_roles_are_enforced(client) -> None:
    sup3 = _h(client, "sup-sec3")
    assert client.get(f"{V1}/sectors/SEC-4/dashboard", headers=sup3).status_code == 403
    assert client.get(f"{V1}/children/PS-15-0001", headers=sup3).status_code == 403
    assert client.get(f"{V1}/children/PS-07-0001", headers=sup3).status_code == 200
    assert client.post(f"{V1}/children/PS-07-0005/measurements", json={"weight_kg": 8.5}, headers=sup3).status_code == 403
    admin = _h(client, "admin")
    assert client.get(f"{V1}/children/PS-07-0001", headers=admin).status_code == 403   # evidence only, no PII
    assert client.get(f"{V1}/blocks/BLK-01/dashboard", headers=_h(client, "aww-07")).status_code == 403
    assert client.put(f"{V1}/admin/flags", json={"ai_ranking": False}, headers=_h(client, "cdpo")).status_code == 403
    assert client.get(f"{V1}/audit", headers=_h(client, "aww-07")).status_code == 403
    assert client.get(f"{V1}/handoffs", headers=_h(client, "aww-07")).status_code == 403


def test_worker_sees_risk_word_supervisor_sees_percentage(client) -> None:
    w = client.get(f"{V1}/children/PS-07-0002", headers=_h(client, "aww-07")).json()["assessment"]
    s = client.get(f"{V1}/children/PS-07-0002", headers=_h(client, "sup-sec3")).json()["assessment"]
    assert "risk" not in w and w["risk_word_hi"]
    assert 0 < s["risk"] < 1


# ------------------------------------------------------------------ worker journey
def test_today_list_matches_the_demo_story(client) -> None:
    t = client.get(f"{V1}/awc/AWC-07/today", headers=_h(client, "aww-07")).json()
    assert t["synthetic"] is True and t["capacity"] == 5 and t["ai_ranking"] is True
    ids = [i["child"]["id"] for i in t["items"]]
    assert ids == ["PS-07-0001", "PS-07-0002", "PS-07-0003", "PS-07-0024", "PS-07-0004"]
    priya, aarav = t["items"][0], t["items"][1]
    assert priya["tier"]["tier"] == "sam" and priya["action"]["rule_id"] == "R-SAM-COMP"
    assert aarav["tier"]["tier"] == "rising" and aarav["action"]["rule_id"] == "R-RISE-THR"
    assert aarav["reason"]["hi"] == "पिछली 2 बार THR नहीं ली"
    assert "risk" not in aarav or aarav["risk"] is None


def test_child_card_has_reasons_sources_and_timeline(client) -> None:
    card = client.get(f"{V1}/children/PS-07-0002", headers=_h(client, "aww-07")).json()
    assert card["child"]["name_hi"] == "आरव" and card["child"]["mother"]
    assert [r["hi"] for r in card["assessment"]["reasons"]] == [
        "3 माह से वज़न 8.0 किलो पर रुका", "पिछली 2 बार THR नहीं ली", "बड़ी बहन का 2024 में SAM इलाज हुआ"]
    assert {s["label"] for s in card["child"]["sources"]} >= {"Poshan Tracker", "FRS", "eKavach", "Family ID"}
    assert card["action"]["text_hi"].startswith("घर जाकर पूछें कि THR क्यों नहीं ली")
    kinds = {e["kind"] for e in card["timeline"]}
    assert {"measurement", "thr", "sibling_sam_treatment", "action_created"} <= kinds
    assert all(g["dq"] != "block" for g in card["growth"])


def test_every_child_read_is_audited_with_purpose(client) -> None:
    client.get(f"{V1}/children/PS-07-0003", headers=_h(client, "aww-07", purpose="home visit"))
    rows = client.get(f"{V1}/audit?entity=child&limit=5", headers=_h(client, "admin")).json()["rows"]
    top = rows[0]
    assert (top["user_id"], top["role"], top["verb"], top["entity_id"], top["why"]) == \
        ("aww-07", "aww", "read", "PS-07-0003", "home visit")
    assert top["at"] and top["request_id"]


def test_kabir_suspicious_weight_then_correction(client) -> None:
    h = _h(client, "aww-07")
    r = client.post(f"{V1}/children/PS-07-0005/measurements",
                    json={"client_id": "kabir-1", "weight_kg": 7.2, "source": "voice"}, headers=h).json()
    assert r["dq"]["status"] == "warn"
    assert r["dq"]["issues"][0]["message_hi"] == "पिछले महीने 8.4 किलो था — 1.2 किलो कम। कृपया दोबारा तौलें।"
    assert r["assessment"]["tier"] == "check" and r["action"]["rule_id"] == "R-DQ"
    assert r["measurement"]["height_carried"] is True
    again = client.post(f"{V1}/children/PS-07-0005/measurements",
                        json={"client_id": "kabir-1", "weight_kg": 7.2}, headers=h).json()
    assert again["idempotent_replay"] and again["measurement"]["id"] == r["measurement"]["id"]
    fixed = client.post(f"{V1}/measurements/{r['measurement']['id']}/correct", json={"weight_kg": 8.5}, headers=h).json()
    assert fixed["dq"]["status"] == "ok" and fixed["assessment"]["tier"] == "ok" and fixed["action"] is None
    assert fixed["routine"]["rule_id"] == "R-OK"
    card = client.get(f"{V1}/children/PS-07-0005", headers=h).json()
    assert card["pending_readings"] == [] and card["growth"][-1]["weight_kg"] == 8.5
    assert client.post(f"{V1}/measurements/{r['measurement']['id']}/correct", json={"weight_kg": 8.6},
                       headers=h).status_code == 409


def test_confirming_a_warned_reading_uses_it(client) -> None:
    h = _h(client, "aww-07")
    last = client.get(f"{V1}/children/PS-07-0006", headers=h).json()["growth"][-1]
    r = client.post(f"{V1}/children/PS-07-0006/measurements", json={"weight_kg": round(last["weight_kg"] * 0.85, 1)},
                    headers=h).json()
    assert r["dq"]["status"] == "warn" and "DQ_WEIGHT_DROP" in r["measurement"]["codes"]
    assert r["assessment"]["abstain"] == "dq_pending" and r["action"]["rule_id"] == "R-DQ"
    c = client.post(f"{V1}/measurements/{r['measurement']['id']}/confirm", headers=h).json()
    assert c["measurement"]["confirmed"] is True
    assert c["assessment"]["abstain"] != "dq_pending" and (c["action"] or {}).get("rule_id") != "R-DQ"
    blocked = client.post(f"{V1}/children/PS-07-0006/measurements", json={"weight_kg": 85.0}, headers=h).json()
    assert blocked["dq"]["status"] == "block"
    assert client.post(f"{V1}/measurements/{blocked['measurement']['id']}/confirm", headers=h).status_code == 409


def test_mark_done_schedules_reweigh(client) -> None:
    h = _h(client, "aww-07")
    card = client.get(f"{V1}/children/PS-07-0002", headers=h).json()
    r = client.post(f"{V1}/actions/{card['action']['id']}/complete", json={"status": "done"}, headers=h).json()
    assert r["updated_action"]["status"] == "done"
    assert r["followup"]["rule_id"] == "R-FU" and r["followup"]["due"] == "2026-12-22"
    assert r["action"]["id"] == r["followup"]["id"]
    ids = [i["child"]["id"] for i in client.get(f"{V1}/awc/AWC-07/today", headers=h).json()["items"]]
    assert "PS-07-0002" not in ids
    assert client.post(f"{V1}/actions/{card['action']['id']}/complete", json={"status": "done"},
                       headers=h).status_code == 409


def test_not_done_needs_reason_and_second_miss_escalates(client) -> None:
    h = _h(client, "aww-07")
    aid = client.get(f"{V1}/children/PS-07-0004", headers=h).json()["action"]["id"]
    assert client.post(f"{V1}/actions/{aid}/complete", json={"status": "not_done"}, headers=h).status_code == 422
    r1 = client.post(f"{V1}/actions/{aid}/complete", json={"status": "not_done", "reason": "away"}, headers=h).json()
    assert r1["updated_action"]["misses"] == 1 and r1["updated_action"]["status"] == "pending"
    client.post(f"{V1}/actions/{aid}/complete", json={"status": "not_done", "reason": "sick"}, headers=h)
    escs = client.get(f"{V1}/escalations", headers=_h(client, "sup-sec3")).json()["escalations"]
    mine = [e for e in escs if e["child_id"] == "PS-07-0004"]
    assert mine and mine[0]["kind"] == "MISSED_TWICE" and mine[0]["name_hi"] == "अनन्या"
    anm = client.get(f"{V1}/escalations", headers=_h(client, "anm-sec3")).json()["escalations"]
    assert all("anm" in e["to_roles"] for e in anm)              # the ANM sees only escalations addressed to her


def test_followups_buckets(client) -> None:
    f = client.get(f"{V1}/followups", headers=_h(client, "aww-07")).json()
    assert set(f["counts"]) == {"overdue", "today", "upcoming"}
    assert all(x["action"]["overdue_days"] > 0 for x in f["overdue"])


def test_offline_sync_is_idempotent(client) -> None:
    h = _h(client, "aww-07")
    batch = {"mutations": [
        {"client_id": "off-1", "kind": "measurement", "child_id": "PS-07-0010", "payload": {"weight_kg": 11.0}},
        {"client_id": "off-2", "kind": "measurement", "child_id": "PS-15-0002", "payload": {"weight_kg": 9.0}},
        {"client_id": "off-3", "kind": "measurement", "child_id": "PS-07-0011", "payload": {}},
    ]}
    r = client.post(f"{V1}/sync", json=batch, headers=h).json()
    assert [x["ok"] for x in r["results"]] == [True, False, False]
    assert r["results"][1]["status"] == 403 and r["results"][2]["status"] == 422
    assert r["today"]["awc"] == "AWC-07"
    r2 = client.post(f"{V1}/sync", json=batch, headers=h).json()
    assert r2["results"][0]["replay"] is True
    card = client.get(f"{V1}/children/PS-07-0010", headers=h).json()
    assert sum(1 for g in card["growth"] if g["date"] == "2026-12-08" and g["weight_kg"] == 11.0) <= 1


# ------------------------------------------------------------------ supervisor / CDPO / ANM
def test_supervisor_dashboard_patterns(client) -> None:
    d3 = client.get(f"{V1}/sectors/SEC-3/dashboard", headers=_h(client, "sup-sec3")).json()
    awc07 = next(r for r in d3["centres"] if r["awc"] == "AWC-07")
    assert awc07["open_sam"] == 1 and awc07["dq_score"] > 90
    d4 = client.get(f"{V1}/sectors/SEC-4/dashboard", headers=_h(client, "sup-sec4")).json()
    awc12 = next(r for r in d4["centres"] if r["awc"] == "AWC-12")
    awc15 = next(r for r in d4["centres"] if r["awc"] == "AWC-15")
    assert awc12["heaping_flag"] and awc12["dq_score"] < 75
    assert any(f["code"] == "referral_escalated" for f in awc15["flags"])
    ref = [e for e in d4["escalations"] if e["kind"] == "SAM_REFERRAL_48H"]
    assert ref and ref[0]["awc"] == "AWC-15" and ref[0]["detail"]["hours_at_escalation"] >= 48
    assert all(e["age_hours"] >= 0 for e in d4["escalations"])


def test_escalation_ack_and_resolve(client) -> None:
    cdpo = _h(client, "cdpo")
    esc = next(e for e in client.get(f"{V1}/escalations", headers=cdpo).json()["escalations"]
               if e["kind"] == "SAM_REFERRAL_48H")
    assert client.post(f"{V1}/escalations/{esc['id']}/ack", json={"note": "NRC called"}, headers=cdpo).json()["status"] == "ack"
    assert client.post(f"{V1}/escalations/{esc['id']}/ack", json={}, headers=_h(client, "sup-sec3")).status_code == 404
    assert client.post(f"{V1}/escalations/{esc['id']}/resolve", json={}, headers=cdpo).json()["status"] == "resolved"
    anm = client.get(f"{V1}/handoffs", headers=_h(client, "anm-sec4")).json()["handoffs"]
    assert any(h["child_id"] == "PS-15-0001" and h["ekavach_stub"]["stub"] for h in anm)


def test_capacity_changes_list_length(client) -> None:
    sup = _h(client, "sup-sec3")
    assert client.put(f"{V1}/awc/AWC-07/capacity", json={"capacity": 2}, headers=sup).json()["capacity"] == 2
    assert len(client.get(f"{V1}/awc/AWC-07/today", headers=_h(client, "aww-07")).json()["items"]) == 2
    assert client.put(f"{V1}/awc/AWC-15/capacity", json={"capacity": 3}, headers=sup).status_code == 403
    assert client.put(f"{V1}/awc/AWC-07/capacity", json={"capacity": 0}, headers=sup).status_code == 422
    client.put(f"{V1}/awc/AWC-07/capacity", json={"capacity": 5}, headers=sup)


def test_kill_switch_applies_live(client) -> None:
    admin = _h(client, "admin")
    h = _h(client, "aww-07")
    assert client.put(f"{V1}/admin/flags", json={"ai_ranking": False}, headers=admin).status_code == 200
    try:
        t = client.get(f"{V1}/awc/AWC-07/today", headers=h).json()
        assert t["ai_ranking"] is False and t["banner"]["hi"]
        assert all(not i["action"]["ai_driven"] for i in t["items"])
        assert t["items"][0]["child"]["id"] == "PS-07-0001"
        card = client.get(f"{V1}/children/PS-07-0003", headers=h).json()
        assert card["assessment"]["ai_used"] is False and card["assessment"]["tier"] != "rising"
    finally:
        client.put(f"{V1}/admin/flags", json={"ai_ranking": True}, headers=admin)
    flags = client.get(f"{V1}/flags", headers=h).json()["flags"]
    assert {f["key"]: f["value"] for f in flags}["ai_ranking"] is True


def test_block_dashboard_and_equity(client) -> None:
    d = client.get(f"{V1}/blocks/BLK-01/dashboard", headers=_h(client, "cdpo")).json()
    assert d["synthetic"] and d["kpis"]["centres"] == 20 and len(d["centres"]) == 20
    assert {s["sector"] for s in d["sectors"]} == {"SEC-3", "SEC-4"}
    assert d["equity"]["sex"] and d["equity"]["social_group"] and len(d["report_card"]) == 4
    assert client.get(f"{V1}/blocks/BLK-02/dashboard", headers=_h(client, "cdpo")).status_code == 403


def test_linkage_review_decision(client) -> None:
    sup = _h(client, "sup-sec3")
    pending = client.get(f"{V1}/linkage/review", headers=sup).json()["pending"]
    assert pending and pending[0]["question_hi"]
    card = pending[0]
    r = client.post(f"{V1}/linkage/pairs/{card['card_id']}/decision", json={"decision": "different"}, headers=sup)
    assert r.status_code == 200 and r.json()["merged"] is False
    assert client.post(f"{V1}/linkage/pairs/{card['card_id']}/decision", json={"decision": "same"},
                       headers=sup).status_code == 409


def test_evidence_endpoints_are_public_and_synthetic(client) -> None:
    for p in ("model/card", "model/fairness", "model/drift", "impact/backtest", "assistant/guardrails"):
        r = client.get(f"{V1}/{p}")
        assert r.status_code == 200 and r.json().get("synthetic") is True


# ------------------------------------------------------------------ seeding
def test_startup_seeding_is_idempotent(client) -> None:
    from sqlalchemy import func, select

    from poshan.core.db import session_factory
    from poshan.core.models import Child, MeasurementRow
    from poshan.core.seed import ensure_seeded

    assert ensure_seeded() is False                 # already current: nothing happens
    with session_factory()() as db:
        before = db.scalar(select(func.count(MeasurementRow.id)))
        assert db.scalar(select(func.count(Child.id))) == 1440
        enc = db.get(Child, "PS-07-0002").identity_enc
        assert "Aarav" not in enc and "आरव" not in enc      # identity is encrypted at rest
    assert ensure_seeded(force=True) is True
    with session_factory()() as db:
        after = db.scalar(select(func.count(MeasurementRow.id)))
    assert after < before                           # app-entered readings were discarded by the reset
    assert ensure_seeded() is False

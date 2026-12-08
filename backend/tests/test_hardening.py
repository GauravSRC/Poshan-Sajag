"""Production guards, PIN lockout, headers, PII scrubbing, the audit chain, failure switches and access logs."""

from __future__ import annotations

import threading
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from poshan.api.main import app
from poshan.core import guards, ratelimit, startup
from poshan.core.audit import audit, verify
from poshan.core.clock import get_clock
from poshan.core.config import Settings, get_settings
from poshan.core.db import postgres_kwargs, session_factory
from poshan.core.models import AuditLog
from poshan.privacy import pii, retention
from poshan.providers import chaos

V1 = "/api/v1"
FAKE_AADHAAR = next(f"23412341234{d}" for d in range(10) if pii.verhoeff_ok(f"23412341234{d}"))


@pytest.fixture(scope="module")
def client():  # type: ignore[no-untyped-def]
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean():  # type: ignore[no-untyped-def]
    ratelimit.reset()
    chaos.reset()
    yield
    ratelimit.reset()
    chaos.reset()


def _h(c: TestClient, user: str) -> dict[str, str]:
    t = c.post(f"{V1}/auth/demo-login", json={"user_id": user, "pin": "1234"}).json()["access_token"]
    return {"Authorization": f"Bearer {t}"}


def _production(**over: object) -> Settings:
    base: dict[str, object] = dict(app_env="production", demo_mode=False, jwt_secret="x" * 40, identity_enc_key="k",
                                   allowed_origins="https://app.example.gov.in", llm_provider="none")
    return Settings(**{**base, **over})  # type: ignore[arg-type]


def test_a_sound_production_configuration_starts() -> None:
    guards.enforce(_production())


@pytest.mark.parametrize(("override", "word"), [
    ({"jwt_secret": "change-me"}, "JWT_SECRET"),
    ({"jwt_secret": "short"}, "JWT_SECRET"),
    ({"identity_enc_key": ""}, "IDENTITY_ENC_KEY"),
    ({"demo_mode": True}, "DEMO_MODE"),
    ({"allowed_origins": "*"}, "ALLOWED_ORIGINS"),
    ({"allowed_origins": "http://localhost:5173"}, "ALLOWED_ORIGINS"),
    ({"llm_provider": "openai_compat"}, "ALLOW_EXTERNAL_LLM"),
])
def test_unsafe_production_configurations_are_refused(override: dict[str, object], word: str) -> None:
    with pytest.raises(guards.UnsafeConfiguration, match=word):
        guards.enforce(_production(**override))


def test_demo_and_dev_are_not_blocked() -> None:
    for env in ("dev", "demo", "test"):
        guards.enforce(Settings(app_env=env, jwt_secret="change-me"))


@pytest.mark.parametrize("path", ["/auth/demo-users", "/auth/demo-login", "/admin/demo-reset", "/admin/chaos"])
def test_demo_endpoints_are_404_in_production(client, monkeypatch, path: str) -> None:  # type: ignore[no-untyped-def]
    admin = _h(client, "admin")
    monkeypatch.setattr(get_settings(), "app_env", "production")
    if path == "/auth/demo-login":
        r = client.post(V1 + path, json={"user_id": "admin", "pin": "1234"})
    elif path == "/admin/demo-reset":
        r = client.post(V1 + path, headers=admin)
    else:
        r = client.get(V1 + path, headers=admin)
    assert r.status_code == 404


def test_pin_lockout_after_five_failures(client) -> None:  # type: ignore[no-untyped-def]
    bad = {"user_id": "aww-03", "pin": "0000"}
    for _ in range(5):
        assert client.post(f"{V1}/auth/demo-login", json=bad).status_code == 401
    locked = client.post(f"{V1}/auth/demo-login", json={"user_id": "aww-03", "pin": "1234"})
    assert locked.status_code == 429 and int(locked.headers["retry-after"]) >= 1


def test_lockout_doubles() -> None:
    for _ in range(6):
        ratelimit.pin_failed("u", now=1000.0)
    ratelimit.check_lock("u", now=1000.0 + 61)
    with pytest.raises(Exception, match="429"):
        ratelimit.check_lock("u", now=1000.0 + 59)


def test_security_headers(client) -> None:  # type: ignore[no-untyped-def]
    r = client.get("/health", headers={"x-forwarded-proto": "https"})
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "microphone=(self)" in r.headers["permissions-policy"]
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "max-age" in r.headers["strict-transport-security"]
    assert "strict-transport-security" not in client.get("/health").headers


def test_scrubber_removes_phone_email_and_aadhaar() -> None:
    out = pii.scrub(f"call 9876543210 or a.b@example.org id {FAKE_AADHAAR} count 123456789012")
    assert "9876543210" not in out and "example.org" not in out and FAKE_AADHAAR not in out
    assert "123456789012" in out  # fails the check digit, so it is not an Aadhaar number


def test_free_text_with_an_aadhaar_number_is_rejected_in_hindi(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post(f"{V1}/assistant/ask", json={"question": f"आधार {FAKE_AADHAAR} वज़न"}, headers=_h(client, "aww-07"))
    assert r.status_code == 422 and "आधार नंबर" in r.text


def test_retention_purge_keeps_the_chain_valid(client) -> None:  # type: ignore[no-untyped-def]
    with session_factory()() as db:
        old = get_clock().now() - timedelta(days=120)
        audit(db, "aww-07", "aww", "ask", "assistant", "PS-07-0002", "old question", {"q": "text"}, at=old)
        audit(db, "aww-07", "aww", "read", "child", "PS-07-0002", "later row")
        db.commit()
        done = {i["what"]: i["purged"] for i in retention.run(db, apply=True)["items"]}
        db.commit()
        assert done["assistant_logs"] == 1
        row = db.scalars(select(AuditLog).where(AuditLog.why == "old question")).one()
        assert row.detail == {"purged": True}
        assert verify(db)["valid"]
        assert {i["what"]: i["eligible"] for i in retention.run(db)["items"]}["assistant_logs"] == 0


def test_audit_chain_verifies_and_detects_tampering(client) -> None:  # type: ignore[no-untyped-def]
    aww, admin = _h(client, "aww-07"), _h(client, "admin")
    assert client.get(f"{V1}/children/PS-07-0002", headers=aww).status_code == 200
    ok = client.get(f"{V1}/audit/verify", headers=admin).json()
    assert ok["valid"] and ok["checked"] > 3
    assert client.get(f"{V1}/audit/verify", headers=aww).status_code == 403

    with session_factory()() as db:
        row = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).offset(1)).first()
        assert row is not None
        original, bad_id = row.why, row.id
        row.why = "edited afterwards"
        db.commit()
    broken = client.get(f"{V1}/audit/verify", headers=admin).json()
    assert broken["valid"] is False and broken["first_bad_id"] == bad_id
    with session_factory()() as db:
        row = db.get(AuditLog, bad_id)
        assert row is not None
        row.why = original
        db.commit()
    assert client.get(f"{V1}/audit/verify", headers=admin).json()["valid"]

    with session_factory()() as db:  # removing the newest row is detected too
        last = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())).first()
        db.delete(last)
        db.commit()
    assert client.get(f"{V1}/audit/verify", headers=admin).json()["truncated"] is True


def test_who_viewed_a_child(client) -> None:  # type: ignore[no-untyped-def]
    aww, sup = _h(client, "aww-07"), _h(client, "sup-sec3")
    client.get(f"{V1}/children/PS-07-0002", headers={**aww, "X-Purpose": "home visit"})
    r = client.get(f"{V1}/children/PS-07-0002/access", headers=sup)
    assert r.status_code == 200 and any(v["user_id"] == "aww-07" for v in r.json()["views"])
    assert client.get(f"{V1}/children/PS-07-0002/access", headers=aww).status_code == 403
    assert client.get(f"{V1}/children/PS-07-0002/access", headers=_h(client, "sup-sec4")).status_code == 403


def _switch(c: TestClient, h: dict[str, str], key: str, value: bool = True) -> None:
    assert c.put(f"{V1}/admin/chaos", json={"key": key, "value": value}, headers=h).status_code == 200


def test_failure_switches_show_each_fallback(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    admin, aww = _h(client, "admin"), _h(client, "aww-07")
    monkeypatch.setattr(get_settings(), "voice_provider_order", "mock,browser")
    assert client.put(f"{V1}/admin/chaos", json={"key": "llm_down", "value": True}, headers=aww).status_code == 403

    _switch(client, admin, "tts_down")
    t = client.post(f"{V1}/voice/tts", json={"text": "नया वाक्य"}, headers=aww).json()
    assert t["use_browser"] is True and t["reason"] == "provider_error"

    _switch(client, admin, "model_unavailable")
    today = client.get(f"{V1}/awc/AWC-07/today", headers=aww).json()
    assert today["items"], "the rules-based list still works"
    assert client.get(f"{V1}/status", headers=admin).json()["chaos"]["model_unavailable"] is True

    _switch(client, admin, "api_offline")
    r = client.get(f"{V1}/awc/AWC-07/today", headers=aww)
    assert r.status_code == 503 and r.headers["retry-after"]
    assert client.get("/health").status_code == 200
    _switch(client, admin, "api_offline", False)
    assert client.get(f"{V1}/awc/AWC-07/today", headers=aww).status_code == 200


def test_provider_status(client) -> None:  # type: ignore[no-untyped-def]
    rows = client.get(f"{V1}/providers/status", headers=_h(client, "admin")).json()["providers"]
    gnani = next(r for r in rows if r["name"] == "gnani" and r["kind"] == "asr")
    assert gnani["configured"] is False and gnani["verified_docs"] == "2026-12-08"


def test_pooled_postgres_hosts_turn_off_prepared_statements() -> None:
    pooled = "postgresql+psycopg://u:p@ep-x-pooler.region.example.tech/db"
    direct = "postgresql+psycopg://u:p@ep-x.region.example.tech/db"
    assert postgres_kwargs(pooled, False)["connect_args"] == {"connect_timeout": 10, "prepare_threshold": None}
    assert postgres_kwargs(direct, False)["connect_args"] == {"connect_timeout": 10}
    assert postgres_kwargs(direct, True)["connect_args"]["prepare_threshold"] is None
    assert postgres_kwargs(direct, False)["pool_pre_ping"] is True


def test_an_empty_database_url_means_sqlite() -> None:
    assert Settings(database_url="  ").database_url == "sqlite:///./poshan.db"


def test_the_server_answers_while_the_database_is_unreachable(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    release = threading.Event()

    def unreachable() -> None:
        release.wait(30)
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(get_settings(), "startup_wait", False)
    monkeypatch.setattr(startup, "_ping", unreachable)
    try:
        with TestClient(app) as c:
            assert c.get("/health").status_code == 200
            assert c.get("/ready").status_code == 503
            waiting = c.get(f"{V1}/auth/demo-users", headers={"Origin": get_settings().origins[0]})
            assert waiting.status_code == 503 and waiting.headers["retry-after"] == "5"
            assert waiting.headers["access-control-allow-origin"] == get_settings().origins[0]
            release.set()
            for _ in range(100):
                if startup.state["error"]:
                    break
                time.sleep(0.05)
            assert c.get("/ready").json()["error"] == "ConnectionError"
            assert c.get("/health").status_code == 200
    finally:
        release.set()
        startup.state.update(pending=False, phase="idle", error=None)

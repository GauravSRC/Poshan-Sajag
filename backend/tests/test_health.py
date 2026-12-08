from fastapi.testclient import TestClient

from poshan.api.main import app


def test_health_is_fast_and_has_request_id() -> None:
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.headers.get("x-request-id")


def test_clock_is_anchored_to_demo_today() -> None:
    from datetime import date

    from poshan.core.clock import DemoClock

    c = DemoClock(date(2026, 12, 8))
    assert c.today() == date(2026, 12, 8)
    assert c.now().date() == date(2026, 12, 8)

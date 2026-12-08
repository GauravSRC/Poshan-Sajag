"""Impact simulator, costs, integration import, FHIR, consent, retention and the never-a-gate rule."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from poshan.api.main import app
from poshan.integration import adapters

V1 = "/api/v1"
SAMPLES = Path(adapters.__file__).resolve().parents[1] / "samples"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        assert c.post(f"{V1}/admin/demo-reset", headers=_h(c, "admin")).status_code == 200
        yield c


def _h(c: TestClient, user: str) -> dict[str, str]:
    r = c.post(f"{V1}/auth/demo-login", json={"user_id": user, "pin": "1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_evidence_bundle_covers_all_criteria(client) -> None:
    d = client.get(f"{V1}/evidence").json()
    assert d["synthetic"] is True
    assert set(d["criteria"]) == {"problem_understanding", "innovation", "technical", "impact", "scalability",
                                  "responsible_ai"}


def test_simulator_is_monotone_in_assumptions(client) -> None:
    def run(**p):
        return client.get(f"{V1}/impact/simulate", params=p).json()

    base = run()
    assert base["inputs"]["effect"] == 0.2
    assert base["band95"][0] <= base["averted_per_1000_children_year"] <= base["band95"][1]
    assert run(effect=0)["averted_per_1000_children_year"] == 0
    assert run(effect=0.4)["averted_per_1000_children_year"] > base["averted_per_1000_children_year"]
    assert run(k=1)["averted_per_1000_children_year"] <= base["averted_per_1000_children_year"]
    assert client.get(f"{V1}/impact/simulate", params={"effect": 0.9}).status_code == 422
    assert base["scale_illustration"]["label"] == "rough illustration"


def test_costs_are_marked_as_placeholders(client) -> None:
    d = client.get(f"{V1}/costs/estimate").json()
    assert "verify before quoting" in d["prices_status"]
    assert d["per_awc_per_month"]["rules_linkage_forecaster"] == 0
    assert d["total_per_awc_per_month"] == pytest.approx(sum(d["per_awc_per_month"].values()), abs=0.05)


@pytest.mark.parametrize("source", sorted(adapters.SOURCES))
def test_every_sample_file_validates(source: str) -> None:
    rows, report = adapters.validate(source, (SAMPLES / f"{source}.csv").read_text(encoding="utf-8"))
    assert rows and report["valid"] == len(rows)
    # only the growth sample carries a deliberately bad row (82 kg)
    assert report["rejected_rows"] == (1 if source == "poshan_tracker" else 0)


def test_import_is_idempotent_and_role_gated(client) -> None:
    body = (SAMPLES / "poshan_tracker.csv").read_bytes()
    url = f"{V1}/integration/import/poshan_tracker"
    assert client.post(url, content=body, headers=_h(client, "aww-07")).status_code == 403
    h = _h(client, "cdpo")
    assert "upsert" not in client.post(url, content=body, headers=h).json()
    first = client.post(url, params={"dry_run": "false"}, content=body, headers=h).json()
    again = client.post(url, params={"dry_run": "false"}, content=body, headers=h).json()
    assert first["upsert"] == {"inserted": 2, "updated": 0, "unchanged": 0}
    assert again["upsert"] == {"inserted": 0, "updated": 0, "unchanged": 2}
    assert first["errors"][0]["field"] == "weight_kg"


def test_fhir_export_is_scoped_and_has_no_identity(client) -> None:
    r = client.get(f"{V1}/children/PS-07-0001/fhir", headers=_h(client, "aww-07"))
    assert r.status_code == 200
    assert r.json()["entry"][0]["resource"]["resourceType"] == "Observation"
    assert "प्रिया" not in r.text and "Priya" not in r.text
    assert client.get(f"{V1}/children/PS-15-0001/fhir", headers=_h(client, "aww-07")).status_code == 403


def test_consent_is_recorded_and_retention_is_a_dry_run(client) -> None:
    r = client.post(f"{V1}/consent", json={"notice_version": "2026-12-v1"}, headers=_h(client, "aww-07")).json()
    assert r == {"recorded": True, "notice_version": "2026-12-v1", "current": True}
    rep = client.get(f"{V1}/privacy/retention", headers=_h(client, "admin")).json()
    assert rep["dry_run"] is True and all(i["purged"] == 0 for i in rep["items"])
    assert client.get(f"{V1}/privacy/retention", headers=_h(client, "aww-07")).status_code == 403


def test_never_a_gate() -> None:
    """No route or handler can block, withhold or deny a ration, meal, referral or service."""
    gate = re.compile(r"(block|deny|withhold|suspend|stop|cancel|reject)[-_/]*(ration|thr|meal|hcm|referral|benefit|service)"
                      r"|(ration|thr|meal|hcm|referral|benefit)[-_/]*(eligib|block|deny|withhold|suspend)", re.I)
    for route in app.routes:
        name = f"{getattr(route, 'path', '')} {getattr(route, 'name', '')}"
        assert not gate.search(name), name
    root = Path(adapters.__file__).resolve().parents[2]
    for f in root.rglob("*.py"):
        for m in re.finditer(r"^\s*(?:async )?def (\w+)", f.read_text(encoding="utf-8"), re.M):
            assert not gate.search(m.group(1)), f"{f.name}:{m.group(1)}"

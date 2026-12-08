"""API contract for /voice/* and /assistant/ask: auth, WAV contract, fallbacks, RBAC, rate limits, log hygiene."""

from __future__ import annotations

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from poshan.api.main import app
from poshan.core import ratelimit
from poshan.core.config import get_settings
from poshan.voice.wav import encode_pcm16

V1 = "/api/v1"
WAV = encode_pcm16(b"\x10\x00" * 16000)


@pytest.fixture(scope="module")
def client():  # type: ignore[no-untyped-def]
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_limits():  # type: ignore[no-untyped-def]
    ratelimit.reset()
    yield
    ratelimit.reset()


def _h(c: TestClient, user: str) -> dict[str, str]:
    t = c.post(f"{V1}/auth/demo-login", json={"user_id": user, "pin": "1234"}).json()["access_token"]
    return {"Authorization": f"Bearer {t}"}


def test_routes_documented(client) -> None:  # type: ignore[no-untyped-def]
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/api/v1/voice/asr", "/api/v1/voice/tts", "/api/v1/assistant/ask", "/api/v1/voice/status"):
        assert p in paths


def test_voice_requires_auth(client) -> None:  # type: ignore[no-untyped-def]
    assert client.post(f"{V1}/voice/asr", content=WAV).status_code == 401
    assert client.post(f"{V1}/assistant/ask", json={"question": "x"}).status_code == 401


def test_asr_without_keys_tells_client_to_use_browser(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "voice_provider_order", "sarvam,bhashini,browser")
    r = client.post(f"{V1}/voice/asr?field=weight", content=WAV, headers={**_h(client, "aww-07"),
                                                                           "content-type": "audio/wav"})
    assert r.status_code == 200 and r.json()["use_browser"] is True


def test_asr_with_mock_provider(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "voice_provider_order", "mock,browser")
    h = {**_h(client, "aww-07"), "content-type": "audio/wav", "x-mock-transcript": quote("सात किलो दो सौ ग्राम")}
    j = client.post(f"{V1}/voice/asr?field=weight", content=WAV, headers=h).json()
    assert j["provider"] == "mock" and j["parsed"]["value"] == 7.2 and j["parsed"]["confirm"] is True
    assert j["parsed"]["readback_hi"] == "सात दशमलव दो किलो"
    bad = client.post(f"{V1}/voice/asr", content=encode_pcm16(b"\x00\x00" * 8000, 8000), headers=h)
    assert bad.status_code == 422 and "16 kHz" in bad.json()["detail"]


def test_parse_and_tts_fallback(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "voice_provider_order", "sarvam,bhashini,browser")
    h = _h(client, "aww-07")
    p = client.post(f"{V1}/voice/parse", json={"text": "छिहत्तर सेंटीमीटर", "field": "height"}, headers=h).json()
    assert p["parsed"]["value"] == 76
    t = client.post(f"{V1}/voice/tts", json={"text": "आज ही NRC भेजें"}, headers=h)
    assert t.status_code == 200 and t.json()["use_browser"] is True
    st = client.get(f"{V1}/voice/status", headers=h).json()
    assert st["llm"]["name"] == "none" and st["tts_order"][-1]["name"] == "browser"


def test_tts_audio_with_mock(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "voice_provider_order", "mock,browser")
    h = _h(client, "aww-07")
    a = client.post(f"{V1}/voice/tts", json={"text": "कृपया दोबारा वज़न लें"}, headers=h)
    b = client.post(f"{V1}/voice/tts", json={"text": "कृपया दोबारा वज़न लें"}, headers=h)
    assert a.headers["content-type"] == "audio/wav" and a.content[:4] == b"RIFF"
    assert a.headers["x-tts-cache"] == "miss" and b.headers["x-tts-cache"] == "hit"


def test_voice_rate_limit(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    h = _h(client, "aww-07")
    codes = [client.post(f"{V1}/voice/parse", json={"text": "सात किलो"}, headers=h).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    # buckets are per user
    assert client.post(f"{V1}/voice/parse", json={"text": "सात किलो"}, headers=_h(client, "aww-08")).status_code == 200


def test_assistant_answers_with_citations(client) -> None:  # type: ignore[no-untyped-def]
    h = _h(client, "aww-07")
    r = client.post(f"{V1}/assistant/ask", json={"child_id": "PS-07-0001", "kind": "what", "question": "क्या करूँ?"},
                    headers=h).json()
    assert r["refused"] is False and r["escalate"] is True and r["provider"] == "template"
    assert r["citations"] and all(c["url"].startswith("https://") for c in r["citations"])
    assert "NRC" in r["answer_hi"]
    why = client.post(f"{V1}/assistant/ask", json={"child_id": "PS-07-0002", "kind": "why", "question": "क्यों?"},
                      headers=h).json()
    assert "THR" in why["answer_hi"] and "app-01" in [c["id"] for c in why["citations"]]


def test_assistant_rbac_and_log_has_no_question_text(client) -> None:  # type: ignore[no-untyped-def]
    h = _h(client, "aww-07")
    assert client.post(f"{V1}/assistant/ask", json={"child_id": "PS-15-0001", "question": "क्यों?"},
                       headers=h).status_code == 403
    secret = "परिवार NRC नहीं जाना चाहता, क्या रेफ़रल टाल सकते हैं? फ़ोन 9876543210"
    r = client.post(f"{V1}/assistant/ask", json={"child_id": "PS-07-0001", "question": secret}, headers=h).json()
    assert r["intent"] == "override" and r["refused"] is True and r["escalate"] is True
    rows = client.get(f"{V1}/audit?entity=assistant&limit=5", headers=_h(client, "admin")).json()["rows"]
    assert rows and rows[0]["entity_id"] == "PS-07-0001" and rows[0]["detail"]["intent"] == "override"
    blob = str(rows)
    assert "9876543210" not in blob and "टाल" not in blob


def test_assistant_kill_switch_and_rate_limit(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from poshan.assistant import evaluate, llm

    admin = _h(client, "admin")
    h = _h(client, "aww-07")
    llm.set_override(evaluate.GroundedMock())
    try:
        on = client.post(f"{V1}/assistant/ask", json={"question": "दस्त के बाद वज़न कब लें?"}, headers=h).json()
        assert on["provider"] == "mock-grounded" and on["ai_generated"] is True
        client.put(f"{V1}/admin/flags", json={"llm_assistant": False}, headers=admin)
        off = client.post(f"{V1}/assistant/ask", json={"question": "दस्त के बाद वज़न कब लें?"}, headers=h).json()
        assert off["provider"] == "template" and off["fallback_reason"] == "kill_switch"
    finally:
        llm.set_override(None)
        client.put(f"{V1}/admin/flags", json={"llm_assistant": True}, headers=admin)
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 2)
    codes = [client.post(f"{V1}/assistant/ask", json={"question": "THR क्या है?"}, headers=h).status_code
             for _ in range(3)]
    assert codes[-1] == 429

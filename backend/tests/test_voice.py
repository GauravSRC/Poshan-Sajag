"""Voice: shared parser fixtures, WAV contract, provider chain and graceful degradation without keys."""

from __future__ import annotations

import json
import struct

import httpx
import pytest

from poshan.core.config import REPO_DIR, get_settings
from poshan.voice import numparse_hi, service, tts_cache
from poshan.voice.providers import bhashini, sarvam
from poshan.voice.wav import WavError, encode_pcm16, inspect

FIXTURES = json.loads((REPO_DIR / "frontend/src/lib/voice/numparse.fixtures.json").read_text(encoding="utf-8"))


def wav(seconds: float = 1.0, rate: int = 16000, channels: int = 1) -> bytes:
    n = int(seconds * rate)
    pcm = b"".join(struct.pack("<h", (i * 37) % 2000 - 1000) for i in range(n * channels))
    data = encode_pcm16(pcm, rate)
    if channels != 1:  # patch the header's channel count
        data = data[:22] + struct.pack("<H", channels) + data[24:]
    return data


# ------------------------------------------------------------------ number parser
def test_fixture_count() -> None:
    assert len(FIXTURES["cases"]) >= 40


@pytest.mark.parametrize("case", FIXTURES["cases"], ids=lambda c: c["text"])
def test_parser_fixture(case: dict) -> None:
    r = numparse_hi.parse(case["text"], case["field"])
    if case["value"] is None:
        assert not r.ok and r.reason == case["reason"]
    else:
        assert r.ok, r
        assert r.value == pytest.approx(case["value"])
        assert r.confirm is True and r.readback_hi
    if case.get("expect_field"):
        assert r.field == case["expect_field"]


@pytest.mark.parametrize("case", FIXTURES["readback"], ids=lambda c: c["text"])
def test_readback(case: dict) -> None:
    assert numparse_hi.readback_hi(case["value"], case["unit"]) == case["text"]


def test_brief_examples() -> None:
    assert numparse_hi.parse("सात किलो दो सौ ग्राम", "weight").value == 7.2
    assert numparse_hi.parse("साढ़े सात किलो", "weight").value == 7.5
    assert numparse_hi.parse("छिहत्तर सेंटीमीटर", "height").value == 76
    assert numparse_hi.parse("ग्यारह दशमलव पाँच सेंटीमीटर", "muac").value == 115


# ------------------------------------------------------------------ WAV contract
def test_wav_contract() -> None:
    assert inspect(wav(1.0)).seconds == 1.0
    for bad, code in [(wav(1.0, rate=8000), "not_16khz"), (wav(1.0, channels=2), "not_mono"), (b"hello" * 20, "not_wav"),
                      (wav(0.05), "too_short")]:
        with pytest.raises(WavError, match=code):
            inspect(bad)
    with pytest.raises(WavError, match="too_large"):
        inspect(wav(1.0) + b"\x00" * 1_000_001)
    long = encode_pcm16(b"\x00\x00" * 16000 * 16)  # 16 s, under 1 MB? 512 KB, yes
    with pytest.raises(WavError, match="too_long"):
        inspect(long)


# ------------------------------------------------------------------ provider chain
@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    s = get_settings()
    for k in ("sarvam_api_key", "bhashini_user_id", "bhashini_ulca_api_key"):
        monkeypatch.setattr(s, k, "")
    monkeypatch.setattr(s, "voice_provider_order", "sarvam,bhashini,browser")
    tts_cache.clear()
    bhashini.clear_cache()
    return s


def test_no_keys_falls_back_to_browser(settings) -> None:  # type: ignore[no-untyped-def]
    out = service.transcribe(wav(), "weight")
    assert out["use_browser"] is True and out["text"] is None
    assert [f["skipped"] for f in out["fallbacks"]] == ["not_configured", "not_configured"]
    audio, meta = service.synthesize("नमस्ते")
    assert audio is None and meta["use_browser"] is True
    st = service.status()
    assert [p["name"] for p in st["asr_order"]] == ["sarvam", "bhashini", "browser"]
    assert st["asr_order"][0]["configured"] is False and st["llm"]["name"] == "none"


def test_mock_provider_is_deterministic(settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "voice_provider_order", "mock,browser")
    a, b = service.transcribe(wav(), "weight"), service.transcribe(wav(), "weight")
    assert a["text"] == b["text"] and a["provider"] == "mock"
    forced = service.transcribe(wav(), "weight", forced_mock="साढ़े सात किलो")
    assert forced["parsed"]["value"] == 7.5 and forced["parsed"]["confirm"] is True


def _patch_client(monkeypatch: pytest.MonkeyPatch, module: object, handler) -> list[httpx.Request]:  # type: ignore[no-untyped-def]
    seen: list[httpx.Request] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    monkeypatch.setattr(module, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(wrapped)))
    return seen


def test_sarvam_success_and_auth_failure_fallback(settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    seen = _patch_client(monkeypatch, sarvam, lambda r: httpx.Response(200, json={"transcript": "आठ किलो"}))
    out = service.transcribe(wav(), "weight")
    assert out["provider"] == "sarvam" and out["parsed"]["value"] == 8
    assert seen[0].headers["api-subscription-key"] == "test-key"
    assert b"saaras:v3" in seen[0].content and b"hi-IN" in seen[0].content and b"transcribe" in seen[0].content

    # 403 (bad key) -> next provider; with mock after it the chain still answers
    monkeypatch.setattr(settings, "voice_provider_order", "sarvam,mock,browser")
    _patch_client(monkeypatch, sarvam, lambda r: httpx.Response(403, json={"error": "forbidden"}))
    out = service.transcribe(wav(), "weight", forced_mock="सात किलो")
    assert out["provider"] == "mock" and "authentication failed" in out["fallbacks"][0]["error"]


def test_sarvam_timeout_degrades(settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    def boom(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    _patch_client(monkeypatch, sarvam, boom)
    out = service.transcribe(wav(), "weight")
    assert out["use_browser"] is True and "ReadTimeout" in out["fallbacks"][0]["error"]


def test_bhashini_pipeline_config_is_cached(settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "bhashini_user_id", "u")
    monkeypatch.setattr(settings, "bhashini_ulca_api_key", "k")
    monkeypatch.setattr(settings, "voice_provider_order", "bhashini,browser")

    def handler(r: httpx.Request) -> httpx.Response:
        if "getModelsPipeline" in str(r.url):
            assert r.headers["userID"] == "u" and r.headers["ulcaApiKey"] == "k"
            assert json.loads(r.content)["pipelineRequestConfig"]["pipelineId"] == "64392f96daac500b55c543cd"
            return httpx.Response(200, json={
                "pipelineInferenceAPIEndPoint": {"callbackUrl": "https://dhruva-api.bhashini.gov.in/services/inference/pipeline",
                                                 "inferenceApiKey": {"name": "Authorization", "value": "abc"}},
                "pipelineResponseConfig": [{"config": [{"serviceId": "ai4bharat/conformer-hi"}]}]})
        assert r.headers["Authorization"] == "abc"
        body = json.loads(r.content)
        assert body["pipelineTasks"][0]["config"]["serviceId"] == "ai4bharat/conformer-hi"
        assert body["inputData"]["audio"][0]["audioContent"]
        return httpx.Response(200, json={"pipelineResponse": [{"output": [{"source": "छिहत्तर सेंटीमीटर"}]}]})

    seen = _patch_client(monkeypatch, bhashini, handler)
    for _ in range(2):
        out = service.transcribe(wav(), "height")
        assert out["provider"] == "bhashini" and out["parsed"]["value"] == 76
    assert sum("getModelsPipeline" in str(r.url) for r in seen) == 1


def test_tts_cache(settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "voice_provider_order", "mock,browser")
    a, m1 = service.synthesize("आज ही NRC भेजें")
    b, m2 = service.synthesize("आज ही NRC भेजें")
    assert a == b and a is not None and a[:4] == b"RIFF"
    assert m1["cache"] == "miss" and m2["cache"] == "hit"
    assert tts_cache.info()["items"] == 1


def test_llm_extraction_only_when_parser_fails(settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from poshan.assistant import llm

    class Extract:
        name = "mock-extract"

        def available(self) -> bool:
            return True

        def complete_json(self, system, user, schema, max_tokens=1024):  # type: ignore[no-untyped-def]
            assert "<transcript>" in user and schema["additionalProperties"] is False
            return {"value": 9.1, "unit": "kg"}

    llm.set_override(Extract())
    try:
        out = service.parse_text("नौ किलो एक सौ ग्राम लगभग, थोड़ा कम ज़्यादा दो तीन", "weight")
        assert out["source"] == "llm" and out["value"] == 9.1 and out["confirm"] is True
        assert service.parse_text("नौ किलो", "weight")["source"] == "parser"
    finally:
        llm.set_override(None)

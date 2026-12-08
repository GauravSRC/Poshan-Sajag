"""Provider registry and the Gnani client: request shapes, every failure path, fallback order and limits.

All transports are mocked; no test makes a network call.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx
import pytest

from poshan.assistant import service as assistant
from poshan.assistant import verifier
from poshan.core.config import Settings, get_settings
from poshan.providers import net, registry
from poshan.voice import service, tts_cache
from poshan.voice.providers import gnani, sarvam
from poshan.voice.providers.base import EmptyResult, ProviderError, ProviderTimeout
from poshan.voice.wav import encode_pcm16

WAV = encode_pcm16(b"\x00\x00" * 16000, 16000)
Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def cfg(monkeypatch: pytest.MonkeyPatch) -> Settings:
    s = get_settings()
    for key in ("gnani_api_key", "sarvam_api_key", "bhashini_user_id", "bhashini_ulca_api_key"):
        monkeypatch.setattr(s, key, "")
    monkeypatch.setattr(s, "voice_provider_order", "gnani,sarvam,browser,mock")
    monkeypatch.setattr(s, "llm_provider", "none")
    tts_cache.clear()
    return s


def mock_http(monkeypatch: pytest.MonkeyPatch, module: object, handler: Handler) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        request.read()
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(module, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(wrapped)))
    return seen


def ok_stt(text: str) -> Handler:
    return lambda r: httpx.Response(200, json={"success": True, "request_id": "r1", "transcript": text})


def raising(exc: type[httpx.HTTPError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc("boom", request=request)

    return handler


def test_default_order_is_gnani_first_and_mock_after_browser() -> None:
    assert Settings.model_fields["voice_provider_order"].default == "gnani,sarvam,browser,mock"


def test_gnani_stt_request_follows_the_documented_shape(cfg, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "gnani_api_key", "k-test")
    seen = mock_http(monkeypatch, gnani, ok_stt("आठ किलो"))
    out = service.transcribe(WAV, "weight")
    assert out["provider"] == "gnani" and out["parsed"]["value"] == 8 and out["reason"] is None
    r = seen[0]
    assert r.method == "POST" and str(r.url) == "https://api.vachana.ai/stt/v3"
    assert r.headers["x-api-key-id"] == "k-test"
    assert r.headers["content-type"].startswith("multipart/form-data")
    for part in (b'name="audio_file"; filename="audio.wav"', b'name="language_code"', b"hi-IN", b"prisma-v3.0"):
        assert part in r.content


def test_gnani_tts_request_and_raw_audio_response(cfg, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "gnani_api_key", "k-test")
    seen = mock_http(monkeypatch, gnani, lambda r: httpx.Response(200, content=WAV))
    audio, meta = service.synthesize("आज वज़न लें")
    assert audio == WAV and meta["provider"] == "gnani"
    r = seen[0]
    assert str(r.url) == "https://api.vachana.ai/api/v1/tts/inference" and r.headers["x-api-key-id"] == "k-test"
    body = __import__("json").loads(r.content)
    assert body["model"] == "timbre-v3.0" and body["language"] == "hi-IN" and body["voice"] == "Shivani"
    assert body["audio_config"]["container"] == "wav" and body["audio_config"]["sample_rate"] == 22050
    assert service.synthesize("आज वज़न लें")[1]["cache"] == "hit" and len(seen) == 1


@pytest.mark.parametrize(("handler", "error"), [
    (lambda r: httpx.Response(401, json={"detail": {"error_code": "INVALID_API_KEY"}}), ProviderError),
    (lambda r: httpx.Response(429, json={"detail": {"error_code": "RATE_LIMITED"}}), ProviderError),
    (lambda r: httpx.Response(503, json={"success": False}), ProviderError),
    (lambda r: httpx.Response(504, json={"code": "UPSTREAM_TIMEOUT"}), ProviderTimeout),
    (lambda r: httpx.Response(200, content=b"<html>"), ProviderError),
    (lambda r: httpx.Response(200, json={"success": False, "transcript": "x"}), ProviderError),
    (ok_stt("   "), EmptyResult),
    (raising(httpx.ReadTimeout), ProviderTimeout),
    (raising(httpx.ConnectError), ProviderError),
])
def test_gnani_stt_failures(cfg, monkeypatch, handler, error) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "gnani_api_key", "k")
    mock_http(monkeypatch, gnani, handler)
    with pytest.raises(error):
        gnani.GnaniASR().transcribe(WAV)


def test_gnani_tts_rejects_a_non_audio_reply(cfg, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "gnani_api_key", "k")
    mock_http(monkeypatch, gnani, lambda r: httpx.Response(200, json={"success": False}))
    audio, meta = service.synthesize("नमस्ते")
    assert audio is None and meta["use_browser"] is True and meta["reason"] == "provider_error"


def test_missing_credentials(cfg) -> None:  # type: ignore[no-untyped-def]
    out = service.transcribe(WAV, "weight")
    assert out["use_browser"] is True and out["reason"] == "not_configured" and out["text"] is None
    assert [t["skipped"] for t in out["fallbacks"]] == ["not_configured", "not_configured"]
    audio, meta = service.synthesize("नमस्ते")
    assert audio is None and meta["reason"] == "not_configured"


def test_gnani_failure_falls_back_to_sarvam(cfg, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "gnani_api_key", "k")
    monkeypatch.setattr(cfg, "sarvam_api_key", "k2")
    mock_http(monkeypatch, gnani, lambda r: httpx.Response(500))
    mock_http(monkeypatch, sarvam, lambda r: httpx.Response(200, json={"transcript": "नौ किलो"}))
    out = service.transcribe(WAV, "weight")
    assert out["provider"] == "sarvam" and out["parsed"]["value"] == 9
    assert out["fallbacks"][0]["provider"] == "gnani" and out["fallbacks"][0]["code"] == "provider_error"


@pytest.mark.parametrize(("handler", "reason"), [
    (raising(httpx.ReadTimeout), "timeout"),
    (lambda r: httpx.Response(500), "provider_error"),
    (ok_stt(""), "empty"),
])
def test_reason_when_every_provider_fails(cfg, monkeypatch, handler, reason) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "gnani_api_key", "k")
    mock_http(monkeypatch, gnani, handler)
    out = service.transcribe(WAV, None)
    assert out["use_browser"] is True and out["reason"] == reason


def test_mock_after_browser_never_answers(cfg) -> None:  # type: ignore[no-untyped-def]
    assert service.transcribe(WAV, None, forced_mock="आठ किलो")["use_browser"] is True


class Slow:
    def __init__(self, seconds: float) -> None:
        self.seconds, self.limit = seconds, 0.0

    def available(self) -> bool:
        return True

    def go(self) -> str:
        self.limit = net.current_timeout()
        time.sleep(self.seconds)
        raise ProviderTimeout("slow")


def test_one_time_budget_covers_the_whole_chain() -> None:
    first, second, third = Slow(0.7), Slow(0.7), Slow(0.7)
    out = registry.call_with_fallback("asr", [("a", first), ("b", second), ("c", third)], lambda p: p.go(),
                                      budget_s=1.6, per_call_s=1.0)
    assert out.provider is None and first.limit == 1.0 and 0.5 <= second.limit < 1.0
    assert out.tried[2] == {"provider": "c", "skipped": "no_time_left"}


def test_circuit_opens_after_three_failures_then_half_opens() -> None:
    for _ in range(3):
        registry.record("asr", "gnani", False, 5, error="provider_error")
    assert registry.circuit("asr", "gnani") == "open"
    assert registry.skip_reason("asr", "gnani", True) == "circuit_open"
    assert registry.circuit("asr", "gnani", now=time.monotonic() + 61) == "half_open"
    registry.record("asr", "gnani", True, 5)
    assert registry.circuit("asr", "gnani") == "closed"


def test_silence_does_not_open_the_circuit() -> None:
    for _ in range(5):
        registry.record("asr", "gnani", False, 5, error="empty")
    assert registry.circuit("asr", "gnani") == "closed"


def test_daily_budget_skips_priced_providers(cfg, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cfg, "provider_daily_budget_inr", 0.01)
    monkeypatch.setattr(cfg, "gnani_api_key", "k")
    registry.record("asr", "gnani", True, 5, units=60)
    out = service.transcribe(WAV, None)
    assert out["reason"] == "budget_exceeded"


@pytest.mark.parametrize(("url", "allowed"), [
    ("https://api.vachana.ai/stt/v3", True),
    ("http://api.vachana.ai/stt/v3", False),
    ("https://api.vachana.ai.evil.example/stt/v3", False),
    ("https://169.254.169.254/latest", False),
])
def test_outbound_host_allowlist(url: str, allowed: bool) -> None:
    assert net.host_allowed(url) is allowed


def test_blocked_host_is_a_provider_failure() -> None:
    with net.client(1.0) as c, pytest.raises(net.BlockedHostError):
        c.get("https://not-listed.example/")


SOURCES = ["3 माह से वज़न 8.0 किलो पर रुका", "WHZ -3 से कम होने पर 24 घंटे में रेफ़र करें", '{"muac_mm": 115}']


@pytest.mark.parametrize("answer", [
    "आरव का वज़न 3 माह से 8 किलो पर रुका है।",
    "वज़न ८.० किलो है।",
    "बाँह का माप 11.5 सेंटीमीटर है।",
    "तीन माह से वज़न आठ किलो है।",
    "एक बार फिर तौलें और परिवार को सलाह दो।",
    "24 घंटे में रेफ़र करें।",
])
def test_grounded_numbers_pass(answer: str) -> None:
    assert verifier.ungrounded_numbers(answer, [*SOURCES, "115 mm"]) == []


@pytest.mark.parametrize("answer", ["वज़न 9.4 किलो है।", "48 घंटे बाद भेजें।", "सात दिन रुकें।", "१२ महीने"])
def test_invented_numbers_are_caught(answer: str) -> None:
    assert verifier.ungrounded_numbers(answer, SOURCES)


def test_last_usable_provider_gets_all_the_remaining_time() -> None:
    only = Slow(0.0)
    registry.call_with_fallback("tts", [("a", only)], lambda p: p.go(), budget_s=6.0, per_call_s=2.0)
    assert only.limit > 5.0


@pytest.mark.parametrize(("question", "kind"), [
    ("आरव का वज़न क्यों रुका है?", "why"),
    ("इसे सूची में क्यों रखा है", "why"),
    ("why is Aarav on the list", "why"),
    ("आरव के लिए क्या करूँ?", "what"),
    ("दस्त में क्या करें?", "free"),
    ("वज़न क्यों गिरता है?", "free"),
])
def test_questions_about_the_child_on_screen(question: str, kind: str) -> None:
    ctx = assistant.ChildCtx("PS-07-0002", "rising", "बढ़ता खतरा", ["3 माह से वज़न रुका"], "R-RISE-THR", "घर जाएँ", False,
                             {}, ["आरव", "Aarav"])
    assert assistant.about_this_child(question, ctx) == kind

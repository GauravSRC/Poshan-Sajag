"""Gnani (Vachana) speech-to-text and text-to-speech over REST.

Request and response shapes follow the vendor's published reference (docs.gnani.ai/api/STT/speech-to-text and
docs.gnani.ai/api/TTS/tts-inference, checked 2026-12-08; see docs/INTEGRATIONS.md). Server side only: the key
is sent in the X-API-Key-ID header and never reaches the browser.
"""

from __future__ import annotations

import httpx

from poshan.core.config import get_settings
from poshan.voice.providers.base import (
    EmptyResult,
    ProviderError,
    http_client,
    raise_for,
    transport_error,
)

STT_URL = "https://api.vachana.ai/stt/v3"
TTS_URL = "https://api.vachana.ai/api/v1/tts/inference"
TTS_MAX_CHARS = 2048


def _headers() -> dict[str, str]:
    return {"X-API-Key-ID": get_settings().gnani_api_key}


class GnaniASR:
    name = "gnani"

    def available(self) -> bool:
        return bool(get_settings().gnani_api_key)

    def transcribe(self, wav: bytes) -> str:
        s = get_settings()
        data = {"language_code": "hi-IN"}
        if s.gnani_stt_model:  # leaving it out selects the vendor's default model
            data["model"] = s.gnani_stt_model
        try:
            with http_client() as c:
                # the file name carries the format: the service detects it from the extension
                r = c.post(STT_URL, headers=_headers(), files={"audio_file": ("audio.wav", wav, "audio/wav")},
                           data=data)
        except httpx.HTTPError as e:
            raise transport_error("gnani", e) from e
        raise_for(r, "gnani")
        try:
            body = r.json()
            ok, text = body["success"], body["transcript"]
        except (ValueError, KeyError, TypeError) as e:
            raise ProviderError("gnani: unexpected response") from e
        if not ok or not isinstance(text, str):
            raise ProviderError("gnani: request not successful")
        if not text.strip():  # documented: an empty transcript is a 200, not an error
            raise EmptyResult("gnani: empty transcript")
        return text.strip()


class GnaniTTS:
    name = "gnani"

    def available(self) -> bool:
        return bool(get_settings().gnani_api_key)

    def synthesize(self, text: str) -> bytes:
        s = get_settings()
        body: dict[str, object] = {
            "text": text[:TTS_MAX_CHARS], "model": s.gnani_tts_model, "language": "hi-IN",
            "audio_config": {"sample_rate": 22050, "num_channels": 1, "sample_width": 2,
                             "encoding": "linear_pcm", "container": "wav"},
        }
        if s.gnani_tts_voice:
            body["voice"] = s.gnani_tts_voice
        try:
            with http_client() as c:
                r = c.post(TTS_URL, headers=_headers(), json=body)
        except httpx.HTTPError as e:
            raise transport_error("gnani", e) from e
        raise_for(r, "gnani")
        if not r.content.startswith(b"RIFF"):  # success is raw audio, not JSON
            raise ProviderError("gnani: response is not WAV audio")
        return r.content

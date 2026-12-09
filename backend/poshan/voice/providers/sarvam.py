"""Sarvam AI speech-to-text (saaras / saarika) and text-to-speech (bulbul)."""

from __future__ import annotations

import base64

import httpx

from poshan.core.config import get_settings
from poshan.voice.providers.base import (
    EmptyResult,
    ProviderError,
    http_client,
    raise_for,
    transport_error,
)

STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_URL = "https://api.sarvam.ai/text-to-speech"


class SarvamASR:
    name = "sarvam"

    def available(self) -> bool:
        return bool(get_settings().sarvam_api_key)

    def transcribe(self, wav: bytes) -> str:
        s = get_settings()
        data = {"model": s.sarvam_stt_model, "language_code": "hi-IN"}
        if s.sarvam_stt_model.startswith("saaras"):
            data["mode"] = "transcribe"
        try:
            with http_client() as c:
                r = c.post(STT_URL, headers={"api-subscription-key": s.sarvam_api_key},
                           files={"file": ("audio.wav", wav, "audio/wav")}, data=data)
        except httpx.HTTPError as e:
            raise transport_error("sarvam", e) from e
        raise_for(r, "sarvam")
        text = (r.json() or {}).get("transcript")
        if not isinstance(text, str) or not text.strip():
            raise EmptyResult("sarvam: empty transcript")
        return text.strip()


class SarvamTTS:
    name = "sarvam"

    def available(self) -> bool:
        return bool(get_settings().sarvam_api_key)

    def synthesize(self, text: str) -> bytes:
        s = get_settings()
        # the language of the text itself: Devanagari is Hindi, anything else is Indian English
        lang = "hi-IN" if any("\u0900" <= ch <= "\u097f" for ch in text) else "en-IN"
        body: dict[str, object] = {"text": text, "target_language_code": lang, "model": s.sarvam_tts_model}
        if s.sarvam_tts_speaker:
            body["speaker"] = s.sarvam_tts_speaker
        try:
            with http_client() as c:
                r = c.post(TTS_URL, headers={"api-subscription-key": s.sarvam_api_key}, json=body)
        except httpx.HTTPError as e:
            raise transport_error("sarvam", e) from e
        raise_for(r, "sarvam")
        audios = (r.json() or {}).get("audios") or []
        if not audios:
            raise ProviderError("sarvam: no audio")
        try:
            return base64.b64decode(audios[0])
        except ValueError as e:
            raise ProviderError("sarvam: bad audio payload") from e

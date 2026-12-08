"""Deterministic offline provider for tests and demos without keys.

The transcript is chosen from a fixed phrase list by a hash of the audio, so the same recording always
gives the same text. The demo can also force a phrase with the `X-Mock-Transcript` request header.
"""

from __future__ import annotations

import hashlib

PHRASES = [
    "सात किलो दो सौ ग्राम",
    "साढ़े आठ किलो",
    "छिहत्तर सेंटीमीटर",
    "ग्यारह दशमलव पाँच सेंटीमीटर",
    "आठ किलो पाँच सौ ग्राम",
]


class MockASR:
    name = "mock"

    def __init__(self, forced: str | None = None) -> None:
        self.forced = forced

    def available(self) -> bool:
        return True

    def transcribe(self, wav: bytes) -> str:
        if self.forced:
            return self.forced
        return PHRASES[hashlib.sha256(wav).digest()[0] % len(PHRASES)]


class MockTTS:
    name = "mock"

    def available(self) -> bool:
        return True

    def synthesize(self, text: str) -> bytes:
        """A short silent 16 kHz WAV (length grows with the text), enough to exercise the cache and client."""
        from poshan.voice.wav import encode_pcm16

        n = min(16000, 800 * max(1, len(text) // 8))
        return encode_pcm16(b"\x00\x00" * n, 16000)

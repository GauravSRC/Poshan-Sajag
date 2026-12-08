"""Speech provider interface. Providers are tried in VOICE_PROVIDER_ORDER; any failure moves on to the next."""

from __future__ import annotations

from typing import Protocol

import httpx

TIMEOUT_S = 8.0


class ProviderError(Exception):
    """A provider could not answer (not configured, auth failure, timeout, bad response)."""


class ASRProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def transcribe(self, wav: bytes) -> str: ...


class TTSProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def synthesize(self, text: str) -> bytes: ...


def http_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(TIMEOUT_S, connect=4.0))


def raise_for(resp: httpx.Response, provider: str) -> None:
    if resp.status_code in (401, 403):
        raise ProviderError(f"{provider}: authentication failed ({resp.status_code})")
    if resp.status_code >= 400:
        raise ProviderError(f"{provider}: HTTP {resp.status_code}")

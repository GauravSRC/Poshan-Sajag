"""Speech provider interface. Providers are tried in VOICE_PROVIDER_ORDER; any failure moves on to the next."""

from __future__ import annotations

from typing import Protocol

import httpx

from poshan.providers import net
from poshan.providers.registry import EmptyResult, ProviderError, ProviderTimeout

__all__ = ["ASRProvider", "EmptyResult", "ProviderError", "ProviderTimeout", "TTSProvider", "http_client",
           "raise_for", "transport_error"]


class ASRProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def transcribe(self, wav: bytes) -> str: ...


class TTSProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def synthesize(self, text: str) -> bytes: ...


def http_client() -> httpx.Client:
    """Allow-listed hosts only; the timeout is whatever is left of the caller's time budget."""
    return net.client()


def transport_error(provider: str, e: httpx.HTTPError) -> ProviderError:
    cls = ProviderTimeout if isinstance(e, httpx.TimeoutException) else ProviderError
    return cls(f"{provider}: {type(e).__name__}")


def raise_for(resp: httpx.Response, provider: str) -> None:
    if resp.status_code in (401, 403):
        raise ProviderError(f"{provider}: authentication failed ({resp.status_code})")
    if resp.status_code == 504:
        raise ProviderTimeout(f"{provider}: HTTP 504")
    if resp.status_code >= 400:
        raise ProviderError(f"{provider}: HTTP {resp.status_code}")

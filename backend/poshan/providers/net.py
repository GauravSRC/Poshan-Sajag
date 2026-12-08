"""Outbound HTTP rules shared by all providers: host allowlist and a per-call time limit."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit

import httpx

from poshan.core.config import get_settings

DEFAULT_TIMEOUT_S = 8.0
_timeout: ContextVar[float] = ContextVar("provider_timeout_s", default=DEFAULT_TIMEOUT_S)


class BlockedHostError(httpx.RequestError):
    """The URL is not HTTPS on an allow-listed host. Treated like any other transport failure."""


def host_allowed(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in ("localhost", "127.0.0.1"):  # a model server on the same machine
        return not get_settings().is_production or host in get_settings().provider_hosts
    return parts.scheme == "https" and host in get_settings().provider_hosts


def _check(request: httpx.Request) -> None:
    if not host_allowed(str(request.url)):
        raise BlockedHostError(f"host not in PROVIDER_HOST_ALLOWLIST: {request.url.host}", request=request)


@contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    token = _timeout.set(max(0.5, seconds))
    try:
        yield
    finally:
        _timeout.reset(token)


def current_timeout() -> float:
    return _timeout.get()


def client(timeout_s: float | None = None) -> httpx.Client:
    t = timeout_s if timeout_s is not None else _timeout.get()
    return httpx.Client(timeout=httpx.Timeout(t, connect=min(4.0, t)), event_hooks={"request": [_check]},
                        follow_redirects=False)

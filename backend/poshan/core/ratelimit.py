"""Per-user sliding-window rate limit (in process) for the voice and assistant endpoints.

One instance is enough for the demo; behind several instances this moves to Redis or the gateway.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

from poshan.core.config import get_settings

WINDOW_S = 60.0
_lock = threading.Lock()
_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def check(bucket: str, user_id: str, limit: int | None = None, now: float | None = None) -> None:
    """Raise 429 when the user has used up `limit` requests in the last minute for this bucket."""
    limit = limit or get_settings().rate_limit_per_minute
    t = time.monotonic() if now is None else now
    with _lock:
        q = _hits[(bucket, user_id)]
        while q and t - q[0] >= WINDOW_S:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(WINDOW_S - (t - q[0])) + 1)
            raise HTTPException(429, detail="rate limit: try again shortly", headers={"Retry-After": str(retry)})
        q.append(t)


# ---- PIN lockout: five wrong PINs lock the account, doubling each further failure
MAX_PIN_FAILURES = 5
LOCK_BASE_S = 30.0
LOCK_MAX_S = 3600.0
_failures: dict[str, tuple[int, float]] = {}


def check_lock(user_id: str, now: float | None = None) -> None:
    t = time.monotonic() if now is None else now
    until = _failures.get(user_id, (0, 0.0))[1]
    if t < until:
        wait = int(until - t) + 1
        raise HTTPException(429, detail="too many wrong PINs: try again later", headers={"Retry-After": str(wait)})


def pin_failed(user_id: str, now: float | None = None) -> None:
    t = time.monotonic() if now is None else now
    with _lock:
        n = _failures.get(user_id, (0, 0.0))[0] + 1
        lock = min(LOCK_MAX_S, LOCK_BASE_S * 2 ** (n - MAX_PIN_FAILURES)) if n >= MAX_PIN_FAILURES else 0.0
        _failures[user_id] = (n, t + lock)


def pin_succeeded(user_id: str) -> None:
    with _lock:
        _failures.pop(user_id, None)


def reset() -> None:
    with _lock:
        _hits.clear()
        _failures.clear()

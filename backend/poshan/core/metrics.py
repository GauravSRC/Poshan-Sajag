"""In-process request metrics (counts, p50/p95 latency) and provider fallback counters."""

from __future__ import annotations

import threading
from collections import defaultdict, deque

_lock = threading.Lock()
_latencies: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=2000))
_counts: dict[str, int] = defaultdict(int)
_status: dict[str, int] = defaultdict(int)
_provider_events: dict[str, int] = defaultdict(int)
_last_provider: dict[str, dict[str, object]] = {}


def record_request(route: str, status_code: int, ms: float) -> None:
    with _lock:
        _latencies[route].append(ms)
        _latencies["__all__"].append(ms)
        _counts[route] += 1
        _status[str(status_code // 100) + "xx"] += 1


def record_provider(kind: str, provider: str, ok: bool, ms: float, fallback_used: bool) -> None:
    with _lock:
        _provider_events[f"{kind}:{provider}:{'ok' if ok else 'fail'}"] += 1
        if fallback_used:
            _provider_events[f"{kind}:fallback"] += 1
        _last_provider[kind] = {"provider": provider, "ok": ok, "ms": round(ms, 1), "fallback_used": fallback_used}


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round(q * (len(s) - 1))))
    return round(s[idx], 2)


def snapshot() -> dict[str, object]:
    with _lock:
        routes = {}
        for route, vals in _latencies.items():
            if route == "__all__":
                continue
            lst = list(vals)
            routes[route] = {"count": _counts[route], "p50_ms": _pct(lst, 0.5), "p95_ms": _pct(lst, 0.95)}
        all_vals = list(_latencies["__all__"])
        return {
            "requests_total": sum(_counts.values()),
            "status": dict(_status),
            "p50_ms": _pct(all_vals, 0.5),
            "p95_ms": _pct(all_vals, 0.95),
            "routes": routes,
            "providers": dict(_provider_events),
            "last_provider": dict(_last_provider),
        }


def last_provider(kind: str) -> dict[str, object] | None:
    with _lock:
        return _last_provider.get(kind)

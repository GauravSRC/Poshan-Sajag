"""Provider registry: one spec per external service, a circuit breaker, a daily budget and ordered fallback.

`call_with_fallback` walks the configured order inside one overall time budget, so a slow provider can
never keep a worker waiting longer than that budget.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from poshan.core import metrics
from poshan.core.config import get_settings
from poshan.core.logging import get_logger, log_event
from poshan.providers import chaos, net

log = get_logger("poshan.providers")

FAILURES_TO_OPEN = 3
OPEN_SECONDS = 60.0
MIN_ATTEMPT_S = 0.5


class ProviderError(Exception):
    """A provider could not answer (auth failure, timeout, bad response)."""

    code = "provider_error"


class ProviderTimeout(ProviderError):
    code = "timeout"


class EmptyResult(ProviderError):
    """The provider answered but heard nothing. Not a fault of the service: the breaker ignores it."""

    code = "empty"


@dataclass(frozen=True)
class Spec:
    name: str
    kind: str                       # asr | tts | llm
    base_url: str
    verified_docs: str | None       # date the request shape was checked against the vendor's docs
    inr_per_unit: float | None      # None = no published price recorded here
    unit: str                       # audio_second | character | call
    data_policy: str
    region: str = "not stated"
    daily_cap_inr: float | None = None


GENERIC_POLICY = "Content is processed by the vendor under its terms. Do not send personal data."

SPECS: dict[tuple[str, str], Spec] = {
    (s.kind, s.name): s for s in (
        Spec("gnani", "asr", "https://api.vachana.ai", "2026-12-08", 20 / 3600, "audio_second", GENERIC_POLICY),
        Spec("gnani", "tts", "https://api.vachana.ai", "2026-12-08", 18 / 10_000, "character", GENERIC_POLICY),
        Spec("sarvam", "asr", "https://api.sarvam.ai", None, 30 / 3600, "audio_second", GENERIC_POLICY),
        Spec("sarvam", "tts", "https://api.sarvam.ai", None, 30 / 10_000, "character", GENERIC_POLICY),
        Spec("bhashini", "asr", "https://meity-auth.ulcacontrib.org", None, None, "call", GENERIC_POLICY, "India"),
        Spec("mock", "asr", "", None, 0.0, "call", "Runs inside the API. Nothing leaves the server."),
        Spec("mock", "tts", "", None, 0.0, "call", "Runs inside the API. Nothing leaves the server."),
        Spec("openai_compat", "llm", "", None, None, "call", GENERIC_POLICY),
        Spec("anthropic", "llm", "https://api.anthropic.com", None, None, "call", GENERIC_POLICY),
    )
}


@dataclass
class _State:
    failures: int = 0
    opened_at: float | None = None
    last_latency_ms: float | None = None
    last_error: str | None = None
    calls_today: int = 0
    cost_today_inr: float = 0.0
    day: date = field(default_factory=date.today)


_lock = threading.Lock()
_states: dict[tuple[str, str], _State] = {}


def _state(kind: str, name: str) -> _State:
    st = _states.setdefault((kind, name), _State())
    today = date.today()  # budgets follow the real calendar, not the demo clock
    if st.day != today:
        st.day, st.calls_today, st.cost_today_inr = today, 0, 0.0
    return st


def reset() -> None:
    with _lock:
        _states.clear()


def circuit(kind: str, name: str, now: float | None = None) -> str:
    with _lock:
        st = _state(kind, name)
        if st.opened_at is None:
            return "closed"
        return "half_open" if (now or time.monotonic()) - st.opened_at >= OPEN_SECONDS else "open"


def over_budget(kind: str, name: str) -> bool:
    spec = SPECS.get((kind, name))
    with _lock:
        mine = _state(kind, name).cost_today_inr
        total = sum(_state(k, n).cost_today_inr for k, n in list(_states))
    budget = get_settings().provider_daily_budget_inr
    return total >= budget > 0 or bool(spec and spec.daily_cap_inr and mine >= spec.daily_cap_inr)


def skip_reason(kind: str, name: str, available: bool) -> str | None:
    if not available:
        return "not_configured"
    if circuit(kind, name) == "open":
        return "circuit_open"
    if over_budget(kind, name):
        return "budget_exceeded"
    return None


def record(kind: str, name: str, ok: bool, ms: float, units: float = 0.0, error: str | None = None,
           fallback_used: bool = False) -> None:
    spec = SPECS.get((kind, name))
    with _lock:
        st = _state(kind, name)
        st.calls_today += 1
        st.last_latency_ms = round(ms, 1)
        st.last_error = error
        if spec and spec.inr_per_unit and ok:
            st.cost_today_inr += spec.inr_per_unit * units
        if ok or error == "empty":
            st.failures, st.opened_at = 0, None
        else:
            st.failures += 1
            if st.failures >= FAILURES_TO_OPEN or st.opened_at is not None:
                st.opened_at = time.monotonic()
    metrics.record_provider(kind, name, ok, ms, fallback_used)
    if not ok:
        log_event(log, "provider_failed", kind=kind, provider=name, error=error, ms=round(ms))


@dataclass
class Outcome:
    value: Any = None
    provider: str | None = None
    ms: float = 0.0
    tried: list[dict[str, Any]] = field(default_factory=list)

    @property
    def reason(self) -> str | None:
        """Why no provider answered, as one code the app can turn into a message."""
        if self.provider is not None:
            return None
        errors = [t["code"] for t in self.tried if "code" in t]
        if "empty" in errors:
            return "empty"
        if errors:
            return "timeout" if all(c == "timeout" for c in errors) else "provider_error"
        skipped = {t.get("skipped") for t in self.tried}
        if "budget_exceeded" in skipped:
            return "budget_exceeded"
        if "circuit_open" in skipped:
            return "provider_error"
        return "not_configured"


def call_with_fallback(kind: str, candidates: list[tuple[str, Any]], invoke: Callable[[Any], Any], *,
                       budget_s: float, per_call_s: float, units: float = 0.0) -> Outcome:
    """`candidates` are (name, provider) pairs in order; a provider needs `available()`."""
    out = Outcome()
    deadline = time.monotonic() + budget_s
    for i, (name, provider) in enumerate(candidates):
        why = skip_reason(kind, name, provider.available())
        if why:
            out.tried.append({"provider": name, "skipped": why})
            continue
        remaining = deadline - time.monotonic()
        if remaining < MIN_ATTEMPT_S:
            out.tried.append({"provider": name, "skipped": "no_time_left"})
            continue
        if chaos.is_on(f"{kind}_down"):
            out.tried.append({"provider": name, "error": "demo switch", "code": "provider_error", "ms": 0})
            continue
        t0 = time.perf_counter()
        try:
            # hold time back for a fallback only when one is actually usable
            has_next = any(skip_reason(kind, n, p.available()) is None for n, p in candidates[i + 1:])
            with net.time_limit(min(per_call_s, remaining) if has_next else remaining):
                value = invoke(provider)
        except ProviderError as e:
            ms = (time.perf_counter() - t0) * 1000
            out.tried.append({"provider": name, "error": str(e), "code": e.code, "ms": round(ms)})
            record(kind, name, False, ms, error=e.code)
            continue
        ms = (time.perf_counter() - t0) * 1000
        record(kind, name, True, ms, units, fallback_used=any("code" in t for t in out.tried))
        out.value, out.provider, out.ms = value, name, ms
        break
    return out


def status(configured: dict[tuple[str, str], bool]) -> list[dict[str, Any]]:
    """One row per (kind, provider) that is registered."""
    rows = []
    for (kind, name), spec in SPECS.items():
        state = circuit(kind, name)
        with _lock:
            st = _state(kind, name)
            rows.append({
                "name": name, "kind": kind, "configured": configured.get((kind, name), False),
                "verified_docs": spec.verified_docs, "circuit": state,
                "healthy": None if st.calls_today == 0 else st.last_error in (None, "empty"),
                "last_latency_ms": st.last_latency_ms, "last_error_code": st.last_error,
                "calls_today": st.calls_today, "est_cost_today_inr": round(st.cost_today_inr, 3),
                "priced": spec.inr_per_unit is not None, "data_policy": spec.data_policy, "region": spec.region,
            })
    return rows

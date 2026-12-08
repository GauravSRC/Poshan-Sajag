"""Slow startup work, done after the server is already listening.

The web server opens its port only when the startup hook returns, so the hook just starts a thread here:
connect to the database, load the committed model, create and seed the tables if needed. Until that finishes
`/health` answers 200, `/ready` answers 503 and API calls are asked to retry. A failure is logged and retried.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import text

from poshan.core.logging import get_logger

log = get_logger("poshan.startup")
RETRY_FIRST_S, RETRY_MAX_S = 2.0, 30.0

state: dict[str, Any] = {"pending": False, "phase": "idle", "error": None}
info: dict[str, Any] = {}


def step[T](name: str, work: Callable[[], T]) -> T:
    """Run one startup step and log how long it took."""
    state["phase"] = name
    log.info("startup: %s ...", name)
    t0 = time.perf_counter()
    result = work()
    log.info("startup: %s ok %dms", name, (time.perf_counter() - t0) * 1000)
    return result


def _ping() -> None:
    from poshan.core.db import get_engine

    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


def _run_once() -> None:
    from poshan.core.seed import ensure_seeded
    from poshan.risk.model import get_model

    t0 = time.perf_counter()
    step("db connect", _ping)
    model = step("model load", get_model)
    reseeded = step("seed", ensure_seeded)
    info.update(seconds=round(time.perf_counter() - t0, 2), reseeded=reseeded, model_version=model.version)
    state.update(pending=False, phase="ready", error=None)
    log.info("startup: ready in %dms (reseeded=%s)", (time.perf_counter() - t0) * 1000, reseeded)


def _run_until_ready(stop: threading.Event) -> None:
    delay = RETRY_FIRST_S
    while not stop.is_set():
        try:
            _run_once()
            return
        except Exception as e:  # keep serving, whatever went wrong
            state["error"] = type(e).__name__
            log.error("startup: %s failed (%s: %s); retrying in %ds", state["phase"], type(e).__name__,
                      str(e).strip()[:300], delay)
            stop.wait(delay)
            delay = min(RETRY_MAX_S, delay * 2)


def begin(wait: bool = False) -> threading.Event:
    """Start the work in a background thread and return the event that stops its retries.
    With `wait` (tests, scripts) it runs here instead, once, and raises on failure."""
    stop = threading.Event()
    state.update(pending=True, phase="starting", error=None)
    info.clear()
    if wait:
        _run_once()
    else:
        threading.Thread(target=_run_until_ready, args=(stop,), name="startup", daemon=True).start()
    return stop

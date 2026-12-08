"""FastAPI application factory.

Startup creates the tables and seeds the demo database from committed artifacts (idempotent: skipped
when the seed bundle, identity key and schema are unchanged), then warms the risk model.
"""

from __future__ import annotations

import asyncio
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from poshan import __version__
from poshan.core import guards, metrics, startup
from poshan.core.config import get_settings
from poshan.core.lean import heavy_modules_loaded, import_lightgbm
from poshan.core.logging import configure_logging, get_logger, request_id_var
from poshan.providers import chaos

import_lightgbm()  # before anything else can pull in pandas / scikit-learn through LightGBM

log = get_logger("poshan.api")
API_PREFIX = "/api/v1"


def rss_mb() -> float | None:
    try:
        import psutil

        return round(psutil.Process().memory_info().rss / 2**20, 1)
    except Exception:  # pragma: no cover - psutil missing
        return None


def peak_rss_mb() -> float | None:
    try:
        import psutil

        if sys.platform == "win32":
            return round(psutil.Process().memory_info().peak_wset / 2**20, 1)
        import resource

        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)  # Linux reports KiB
    except Exception:  # pragma: no cover
        return None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Only cheap work here: the port opens when this reaches `yield`. The rest runs in the background.
    import anyio.to_thread

    t0 = time.perf_counter()
    settings = get_settings()
    # Bound concurrent sync handlers (Starlette's default is 40): keeps peak memory well under 512 MB
    # and matches the database pool size.
    anyio.to_thread.current_default_thread_limiter().total_tokens = settings.api_threads
    log.info("startup: config ok %dms (env=%s db=%s)", (time.perf_counter() - t0) * 1000, settings.app_env,
             "sqlite" if settings.is_sqlite else "postgres")
    stop = startup.begin(wait=settings.startup_wait)
    log.info("startup: serving, %dms", (time.perf_counter() - t0) * 1000)
    try:
        yield
    finally:
        stop.set()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    guards.enforce(settings)
    app = FastAPI(
        title="Poshan Sajag API",
        version=__version__,
        description="Child nutrition early warning and follow-up co-pilot. Synthetic demo data.",
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    # registered before CORS, so that CORS wraps it and the browser can read the 503
    @app.middleware("http")
    async def startup_gate(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        path = request.url.path
        if (startup.state["pending"] and path.startswith(f"{API_PREFIX}/")
                and path not in (f"{API_PREFIX}/ready", f"{API_PREFIX}/metrics")):
            return JSONResponse({"detail": "The server is starting. Try again shortly."}, status_code=503,
                                headers={"Retry-After": "5"})
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_request_bytes:
            return JSONResponse({"detail": "request too large"}, status_code=413, headers={"x-request-id": rid})
        path = request.url.path
        # demo failure switches; the switch panel itself, login and health stay reachable
        if path.startswith(API_PREFIX) and not path.startswith((f"{API_PREFIX}/admin", f"{API_PREFIX}/auth")):
            if chaos.is_on("api_offline"):
                return JSONResponse({"detail": "API offline (demo switch)"}, status_code=503,
                                    headers={"Retry-After": "10", "x-request-id": rid})
            if chaos.is_on("slow_network"):
                await asyncio.sleep(2)
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        ms = (time.perf_counter() - start) * 1000
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        metrics.record_request(f"{request.method} {path}", response.status_code, ms)
        response.headers["x-request-id"] = rid
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["x-frame-options"] = "DENY"
        response.headers["referrer-policy"] = "no-referrer"
        response.headers["permissions-policy"] = "microphone=(self), camera=(), geolocation=()"
        if request.headers.get("x-forwarded-proto", request.url.scheme) == "https":
            response.headers["strict-transport-security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        """Liveness probe. Does not touch the database."""
        return {"status": "ok", "version": __version__}

    @app.get("/ready", tags=["ops"])
    @app.get(f"{API_PREFIX}/ready", tags=["ops"], include_in_schema=False)
    def ready() -> JSONResponse:
        """Readiness: database reachable, seeded, model loaded."""
        from sqlalchemy import text

        from poshan.core.db import session_factory
        from poshan.core.seed import seeded_at

        if startup.state["pending"]:
            return JSONResponse({"ready": False, "phase": startup.state["phase"], "error": startup.state["error"]},
                                status_code=503)
        try:
            with session_factory()() as db:
                db.execute(text("SELECT 1"))
                seeded = seeded_at(db)
        except Exception as e:  # pragma: no cover - depends on the database
            return JSONResponse({"ready": False, "error": type(e).__name__}, status_code=503)
        ok = seeded is not None and bool(startup.info.get("model_version"))
        return JSONResponse({"ready": ok, "seeded_at": seeded, **startup.info}, status_code=200 if ok else 503)

    @app.get("/metrics", tags=["ops"])
    @app.get(f"{API_PREFIX}/metrics", tags=["ops"], include_in_schema=False)
    async def get_metrics() -> dict[str, Any]:
        """Request counts, p50/p95 latency, model version, provider fallbacks, memory, pool and threads."""
        import anyio.to_thread

        from poshan.core.db import get_engine

        lim = anyio.to_thread.current_default_thread_limiter()
        pool = get_engine().pool
        return {**metrics.snapshot(), "model_version": startup.info.get("model_version"),
                "startup_seconds": startup.info.get("seconds"), "rss_mb": rss_mb(), "peak_rss_mb": peak_rss_mb(),
                "heavy_modules_loaded": heavy_modules_loaded(),
                "threads": {"limit": lim.total_tokens, "busy": lim.borrowed_tokens},
                "db_pool": {"checked_out": getattr(pool, "checkedout", lambda: None)(),
                            "size": getattr(pool, "size", lambda: None)()}}

    from poshan.api.routers import (
        admin,
        assistant,
        auth,
        evidence,
        integration,
        integrity,
        ops,
        supervisor,
        voice,
        worker,
    )

    for r in (auth.router, worker.router, supervisor.router, admin.router, evidence.router, voice.router,
              assistant.router, integration.router, ops.router, integrity.router):
        app.include_router(r, prefix=API_PREFIX)
    return app


app = create_app()

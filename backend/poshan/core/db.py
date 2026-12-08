"""SQLAlchemy engine and session factory. SQLite locally, Postgres when DATABASE_URL points to one."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from poshan.core.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def postgres_kwargs(url: str, disable_prepared: bool, connect_timeout_s: int = 10) -> dict[str, Any]:
    connect_args: dict[str, Any] = {"connect_timeout": connect_timeout_s}
    kwargs: dict[str, Any] = {"pool_pre_ping": True, "pool_recycle": 300, "pool_timeout": 10,
                              "connect_args": connect_args}
    # transaction poolers hand each transaction to a different server connection, which breaks
    # psycopg's automatic prepared statements
    if disable_prepared or "-pooler" in (make_url(url).host or ""):
        connect_args["prepare_threshold"] = None
    return kwargs


def _make_engine(url: str) -> Engine:
    settings = get_settings()
    threads = settings.api_threads
    # Handlers run on at most `threads` worker threads and end their transaction before returning, so
    # each holds at most one connection; the overflow covers sessions still closing on the event loop.
    kwargs: dict[str, Any] = {"future": True, "pool_size": settings.db_pool_size or threads + 2,
                              "max_overflow": threads,
                              "pool_timeout": 30}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    else:
        kwargs.update(postgres_kwargs(url, settings.db_disable_prepared, settings.db_connect_timeout_s))
    eng = create_engine(url, **kwargs)
    if eng.dialect.name == "postgresql":
        # set inside each transaction: poolers reject or lose session-level settings
        limits = (f"SELECT set_config('statement_timeout', '{int(settings.db_statement_timeout_ms)}', true), "
                  f"set_config('lock_timeout', '{int(settings.db_lock_timeout_ms)}', true)")

        @event.listens_for(eng, "begin")
        def _timeouts(conn: Any) -> None:
            conn.exec_driver_sql(limits)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn: Any, _: Any) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    return eng


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        _engine = _make_engine(get_settings().database_url)
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _session_factory is not None
    return _session_factory


def reset_engine() -> None:
    """Drop the cached engine (tests switch databases between modules)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine, _session_factory = None, None


async def get_db() -> AsyncIterator[Session]:
    """Request-scoped session. Async on purpose: the session is created lazily (no I/O) and closed on the
    event loop, so a finished request returns its connection to the pool without waiting for a worker
    thread. All queries still run in the sync handlers' threads."""
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()

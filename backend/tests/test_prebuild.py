"""The database written at build time is found current at startup; a hosted database is never touched."""

from __future__ import annotations

import pytest

from poshan.core import seed
from poshan.core.config import get_settings
from poshan.core.db import reset_engine


def test_prebuilt_database_is_not_seeded_again(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'demo.db').as_posix()}")
    get_settings.cache_clear()
    reset_engine()
    try:
        seed.main(["--prebuild"])
        assert seed.ensure_seeded() is False
        monkeypatch.setenv("DEMO_TODAY", "2026-12-09")  # another demo day: the file no longer fits
        get_settings.cache_clear()
        with seed.session_factory()() as db:
            assert not seed.is_current(db)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        reset_engine()


def test_prebuild_leaves_a_hosted_database_alone(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@db.invalid/poshan")
    get_settings.cache_clear()
    monkeypatch.setattr(seed, "ensure_seeded", lambda force=False: pytest.fail("must not seed"))
    try:
        assert seed.prebuild() is False
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()

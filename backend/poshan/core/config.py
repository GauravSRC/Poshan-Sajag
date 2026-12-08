"""Application settings loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ARTIFACTS_DIR = BACKEND_DIR / "artifacts"
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    # blank variables (easy to create in a hosting dashboard) fall back to the defaults
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    app_env: str = "dev"
    demo_today: date = date(2026, 12, 8)
    database_url: str = "sqlite:///./poshan.db"
    jwt_secret: str = "dev-only-insecure-jwt-secret-change-me-in-production"
    jwt_ttl_hours: int = 12
    identity_enc_key: str = ""
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"

    ai_ranking: bool = True
    llm_assistant: bool = True

    llm_provider: str = "none"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""
    openai_compat_model: str = ""
    llm_timeout_s: float = 8.0

    voice_provider_order: str = "sarvam,bhashini,browser"
    sarvam_api_key: str = ""
    sarvam_stt_model: str = "saaras:v3"
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_speaker: str = ""
    bhashini_user_id: str = ""
    bhashini_ulca_api_key: str = ""
    bhashini_pipeline_id: str = "64392f96daac500b55c543cd"

    max_request_bytes: int = 2_000_000
    api_threads: int = 8          # concurrent sync handlers; bounds memory on a 512 MB instance
    rate_limit_per_minute: int = 30
    artifacts_dir: Path = Field(default=ARTIFACTS_DIR)

    @field_validator("database_url")
    @classmethod
    def _normalise_db_url(cls, v: str) -> str:
        # Hosted Postgres providers hand out postgres:// or postgresql:// URLs;
        # SQLAlchemy needs the psycopg (v3) driver spelled out.
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://") :]
        if v.startswith("postgresql://"):
            v = "postgresql+psycopg://" + v[len("postgresql://") :]
        return v

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def voice_order(self) -> list[str]:
        return [p.strip().lower() for p in self.voice_provider_order.split(",") if p.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()

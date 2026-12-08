"""Secure-by-default checks. In production the API refuses to start with a demo-grade configuration."""

from __future__ import annotations

from poshan.core.config import Settings

MIN_SECRET_BYTES = 32


class UnsafeConfiguration(RuntimeError):
    pass


def production_problems(s: Settings) -> list[str]:
    problems: list[str] = []
    secret = s.jwt_secret
    if not secret or "change-me" in secret or len(secret.encode()) < MIN_SECRET_BYTES:
        problems.append(f"JWT_SECRET must be a random value of at least {MIN_SECRET_BYTES} bytes")
    if not s.identity_enc_key:
        problems.append("IDENTITY_ENC_KEY must be set")
    if s.demo_mode:
        problems.append("DEMO_MODE must be false")
    if any(o == "*" or "localhost" in o or "127.0.0.1" in o for o in s.origins):
        problems.append("ALLOWED_ORIGINS must not contain * or localhost")
    if s.llm_provider.strip().lower() != "none" and not s.allow_external_llm:
        problems.append("an LLM provider is configured: set ALLOW_EXTERNAL_LLM=true to confirm, or LLM_PROVIDER=none")
    return problems


def enforce(s: Settings) -> None:
    if not s.is_production:
        return
    problems = production_problems(s)
    if problems:
        raise UnsafeConfiguration(
            "refusing to start in production (use APP_ENV=demo for the synthetic demo): " + "; ".join(problems))

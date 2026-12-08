"""Feature flags / AI kill switch, stored in the database so a change applies live to every request.

AI_RANKING=false  -> tiers and lists use the safety rules, data-quality checks and overdue follow-ups only.
LLM_ASSISTANT=false -> the assistant answers from the knowledge base only (no LLM call).
Defaults come from the environment the first time the table is seeded.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from poshan.core.config import get_settings
from poshan.core.models import Flag

FLAGS = {
    "ai_ranking": {"hi": "AI जोखिम क्रम", "en": "AI risk ranking (forecaster)"},
    "llm_assistant": {"hi": "LLM सहायक", "en": "LLM assistant"},
}


def defaults() -> dict[str, bool]:
    s = get_settings()
    return {"ai_ranking": s.ai_ranking, "llm_assistant": s.llm_assistant}


def ensure(db: Session) -> None:
    for k, v in defaults().items():
        if db.get(Flag, k) is None:
            db.add(Flag(key=k, value=v))


def get_all(db: Session) -> dict[str, bool]:
    out = defaults()
    for f in db.query(Flag).all():
        out[f.key] = bool(f.value)
    return out


def is_on(db: Session, key: str) -> bool:
    f = db.get(Flag, key)
    return defaults()[key] if f is None else bool(f.value)


def set_flag(db: Session, key: str, value: bool, by: str, now: datetime) -> None:
    if key not in FLAGS:
        raise KeyError(key)
    f = db.get(Flag, key)
    if f is None:
        db.add(Flag(key=key, value=value, updated_at=now, updated_by=by))
    else:
        f.value, f.updated_at, f.updated_by = value, now, by

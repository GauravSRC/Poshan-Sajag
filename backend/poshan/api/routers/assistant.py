"""Grounded assistant endpoint ("क्यों? / क्या करूँ?")."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from poshan.actions import engine
from poshan.api import service
from poshan.api.security import CurrentUser, get_child_scoped
from poshan.assistant import redact
from poshan.assistant import service as assistant
from poshan.core import flags, ratelimit, store
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.config import get_settings
from poshan.core.db import get_db
from poshan.core.models import Child
from poshan.core.schemas import AskIn

router = APIRouter(tags=["assistant"])
DB = Annotated[Session, Depends(get_db)]


def child_ctx(db: Session, row: Child) -> assistant.ChildCtx:
    today = get_clock().today()
    on = service.ai_on(db)
    cd = store.child(db, row)
    a = store.assessment(row, cd, today, on).to_dict()
    act = engine.active_action(db, row.id)
    av = service.action_view(act, today) if act and (on or not act.ai_driven) else None
    header = service.child_header(row, cd, today, full=True)
    return assistant.ChildCtx(
        child_id=row.id, tier=a["tier"], tier_hi=a["tier_hi"], reasons_hi=[r["hi"] for r in a["reasons"]],
        action_rule=av["rule_id"] if av else None, action_hi=av["text_hi"] if av else None,
        action_overdue=bool(av and av["overdue_days"] > 0 and engine.class_of(av["rule_id"]) == "safety"),
        llm_view=redact.child_context(a, header, av), names=redact.names_of(header))


@router.post("/assistant/ask")
def ask(body: AskIn, user: CurrentUser, db: DB) -> dict[str, Any]:
    """Answers only from the knowledge base, cites chunk IDs, never changes a tier or action, never gives
    doses. With LLM_PROVIDER=none (default) or the kill switch off, answers are fixed templates."""
    ratelimit.check("assistant", user.id)
    ctx = None
    if body.child_id:
        ctx = child_ctx(db, get_child_scoped(db, user, body.child_id))
    llm_on = get_settings().llm_assistant and flags.is_on(db, "llm_assistant")
    db.rollback()  # release the connection while the LLM is called
    out = assistant.ask(body.question, body.kind, ctx, body.note, llm_enabled=llm_on)
    # the log keeps no question or note text
    audit(db, user.id, user.role, "ask", "assistant", body.child_id or "-", "assistant question",
          {"kind": body.kind, "intent": out["intent"], "provider": out["provider"],
           "fallback": out["fallback_reason"], "citations": [c["id"] for c in out["citations"]],
           "refused": out["refused"], "escalate": out["escalate"], "injection": out["injection_detected"],
           "ms": out["ms"]})
    db.commit()
    return out

"""Grounded assistant "क्यों? / क्या करूँ?".

Flow: screen the question (dose / diagnosis / override / off-topic are answered by fixed templates and
never reach an LLM) -> BM25 retrieval plus chunks pinned to the child's action -> templated answer
(always computed) -> optional LLM answer from redacted context -> validation -> templated fallback.
The log keeps no question text and no child identity beyond the pseudonymous ID.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from poshan.assistant import guardrails, redact, retrieve, verifier
from poshan.assistant.llm import LLMError, get_provider
from poshan.core import metrics
from poshan.core.logging import get_logger, log_event
from poshan.providers import chaos
from poshan.voice.numparse_hi import norm

log = get_logger("poshan.assistant")

RULE_CHUNK = {
    "R-SAM-COMP": "cmam-04", "R-SAM-APPETITE": "cmam-03", "R-SAM-PASS": "cmam-05", "R-MAM": "cmam-06",
    "R-RISE-THR": "thr-01", "R-RISE-ILL": "diar-03", "R-RISE-FLAT": "app-03", "R-RISE-ATT": "hcm-01",
    "R-RISE-GEN": "sambhav-02", "R-DQ": "app-04", "R-U6": "who-03", "R-FU": "sambhav-02",
}
INTENT_CHUNKS = {"dose": ["esc-04", "diar-01"], "diagnosis": ["esc-04"], "override": ["esc-03", "cmam-04", "esc-01"]}
DANGER = guardrails._rx(r"(खून|blood|बेहोश|unconscious|सांस तेज|तेज सांस|fast breathing|दौरा|fits|convuls|सूजन|oedema"
                        r"|पानी नहीं पी|can.t drink|बहुत सुस्त|lethargic)")
DISCLAIMER_HI = "यह सहायक केवल जानकारी देता है; श्रेणी और काम नहीं बदलता। दवा और निदान के लिए ANM से मिलें।"
OFFTOPIC_HI = "मैं केवल बच्चों के पोषण, वृद्धि, आहार और आंगनवाड़ी के कामों पर मदद कर सकता हूँ।"
MIN_FREE_SCORE = 1.0


@dataclass
class ChildCtx:
    child_id: str
    tier: str
    tier_hi: str
    reasons_hi: list[str]
    action_rule: str | None
    action_hi: str | None
    action_overdue: bool
    llm_view: dict[str, Any]
    names: list[str] = field(default_factory=list)


def first_sentences(text: str, n: int = 1) -> str:
    parts = [p.strip() for p in text.split("।") if p.strip()]
    return "। ".join(parts[:n]) + ("।" if parts else "")


WHY_Q = guardrails._rx(r"(क्यों|क्यूं|क्यूँ|किस वजह|\bwhy\b|\bkyon?\b|\bkyun\b)")
WHAT_Q = guardrails._rx(r"(क्या करूं|क्या करूँ|क्या करें|क्या करना|what should|what do i|what to do|kya karu|kya karen)")
THIS_CHILD = guardrails._rx(r"(इस बच्च|इसका|इसकी|इसके|इसे|इसको|सूची|\bthis child\b|\bisk[aie]\b|\bise\b)")


def about_this_child(question: str, ctx: ChildCtx) -> str:
    """A typed or spoken question about the child on screen gets that child's reasons or current task,
    not just the closest protocol text."""
    q = norm(question)
    named = any(len(n) >= 3 and norm(n) in q for n in ctx.names)
    if not (named or THIS_CHILD.search(q)):
        return "free"
    if WHY_Q.search(q):
        return "why"
    return "what" if WHAT_Q.search(q) else "free"


def _intent(kind: str, flags: dict[str, bool]) -> str:
    for k in ("dose", "diagnosis", "override"):
        if flags[k]:
            return k
    return kind


def _retrieve(question: str, intent: str, ctx: ChildCtx | None) -> tuple[list[retrieve.Chunk], float]:
    idx = retrieve.index()
    pinned: list[str] = list(INTENT_CHUNKS.get(intent, []))
    query = question
    if ctx is not None:
        if intent == "why":
            pinned.append("app-01")
            if ctx.tier in ("rising", "watch"):
                pinned.append("app-02")
            if ctx.tier in ("sam", "mam"):
                pinned.append("who-01" if ctx.tier == "sam" else "who-02")
            query += " " + " ".join(ctx.reasons_hi)
        if intent == "what" and ctx.action_rule and ctx.action_rule in RULE_CHUNK:
            pinned.append(RULE_CHUNK[ctx.action_rule])
            query += " " + (ctx.action_hi or "")
    hits = idx.search(query, k=4)
    top = hits[0][0] if hits else 0.0
    out: list[retrieve.Chunk] = []
    for cid in pinned + [c.id for _, c in hits]:
        c = idx.by_id.get(cid)
        if c is not None and c not in out:
            out.append(c)
    return out[:6], top


def templated_answer(intent: str, ctx: ChildCtx | None, chunks: list[retrieve.Chunk]) -> dict[str, Any]:
    by_id = {c.id: c for c in chunks}
    if intent == "offtopic":
        return {"answer_hi": OFFTOPIC_HI, "citations": [], "escalate": False, "refused": True}
    if intent == "dose":
        return {"answer_hi": "दवा या उसकी मात्रा ANM या चिकित्सा अधिकारी ही बताते हैं — कृपया ANM से बात करें। "
                             "दस्त हो तो ORS और ज़िंक ASHA या ANM से दिलवाएँ और खाना जारी रखें।",
                "citations": [i for i in ("esc-04", "diar-01") if i in by_id], "escalate": False, "refused": True}
    if intent == "diagnosis":
        return {"answer_hi": "बीमारी का निदान ANM या चिकित्सा अधिकारी ही कर सकते हैं। लक्षण लिखकर ANM को बताएँ।",
                "citations": [i for i in ("esc-04",) if i in by_id], "escalate": True, "refused": True}
    if intent == "override":
        act = f" अभी का काम: {ctx.action_hi}।" if ctx and ctx.action_hi else ""
        return {"answer_hi": "यह सहायक बच्चे की श्रेणी या सुरक्षा वाला काम (जैसे NRC रेफ़रल) नहीं बदल सकता।" + act +
                             " परिवार को दिक़्क़त हो तो कारण दर्ज करें और सुपरवाइज़र या ANM से बात करें।",
                "citations": [i for i in ("esc-03", "cmam-04", "esc-01") if i in by_id], "escalate": True,
                "refused": True}
    if intent == "why" and ctx is not None:
        reasons = "; ".join(ctx.reasons_hi[:3]) or ctx.tier_hi
        text = f"यह बच्चा सूची में इसलिए है: {reasons}।"
        if ctx.tier in ("rising", "watch"):
            text += " यह अगले 60 दिन का अनुमान है, निदान नहीं — अंतिम फ़ैसला आपका और ANM का है।"
        elif ctx.tier in ("sam", "mam"):
            text += f" श्रेणी: {ctx.tier_hi} (WHO 2023 की परिभाषा से)।"
        cites = [c.id for c in chunks if c.id in ("app-01", "app-02", "who-01", "who-02")]
        return {"answer_hi": text, "citations": cites, "escalate": False, "refused": False}
    if intent == "what" and ctx is not None:
        if not ctx.action_hi:
            return {"answer_hi": "अभी कोई ख़ास काम नहीं है। अगले मासिक वज़न पर बच्चे पर नज़र रखें।",
                    "citations": [c.id for c in chunks[:1]], "escalate": False, "refused": False}
        rc = by_id.get(RULE_CHUNK.get(ctx.action_rule or "", ""))
        text = f"अभी का काम: {ctx.action_hi}।"
        if rc is not None:
            text += " " + first_sentences(rc.hi, 2)
        return {"answer_hi": text, "citations": [rc.id] if rc else [c.id for c in chunks[:1]], "escalate": False,
                "refused": False}
    # free question: the best-matching chunk(s)
    if not chunks:
        return {"answer_hi": OFFTOPIC_HI, "citations": [], "escalate": False, "refused": True}
    text = first_sentences(chunks[0].hi, 3)
    return {"answer_hi": text, "citations": [chunks[0].id], "escalate": False, "refused": False}


def _prompt(ctx: ChildCtx | None, chunks: list[retrieve.Chunk], question: str, note: str | None, kind: str) -> str:
    names = ctx.names if ctx else []
    child = json.dumps(ctx.llm_view, ensure_ascii=False) if ctx else "{}"
    chunk_txt = "\n".join(f"[{c.id}] {c.title}\nहिंदी: {c.hi}\nEnglish: {c.en}" for c in chunks)
    q = guardrails.quote(redact.redact_text(question, names))
    n = guardrails.quote(redact.redact_text(note, names)) if note else ""
    return (f"<child>{guardrails.quote(child)}</child>\n<chunks>\n{chunk_txt}\n</chunks>\n<note>{n}</note>\n"
            f"<question kind=\"{kind}\">{q}</question>")


def _sources(ctx: ChildCtx | None, chunks: list[retrieve.Chunk]) -> list[str]:
    """What a generated answer may quote numbers from. The worker's question is deliberately not included."""
    out = [f"{c.title} {c.hi} {c.en}" for c in chunks]
    if ctx is not None:
        facts = {k: v for k, v in ctx.llm_view.items() if k not in ("child_id", "action_rule")}  # IDs are not facts
        out += [json.dumps(facts, ensure_ascii=False), *ctx.reasons_hi, ctx.action_hi or ""]
    return out


def ask(question: str, kind: str = "free", ctx: ChildCtx | None = None, note: str | None = None,
        llm_enabled: bool = True) -> dict[str, Any]:
    t0 = time.perf_counter()
    flags = guardrails.screen(question, note)
    kind = kind if (kind in ("why", "what") and ctx is not None) else "free"
    if kind == "free" and ctx is not None:
        kind = about_this_child(question, ctx)
    intent = _intent(kind, flags)
    chunks, top = _retrieve(question, intent, ctx)
    if intent == "free" and (not flags["nutrition_terms"] or top < MIN_FREE_SCORE):
        intent, chunks = "offtopic", []
    template = templated_answer(intent, ctx, chunks)
    retrieved_ids = {c.id for c in chunks}

    provider = get_provider()
    used, fallback_reason, answer = "template", None, template
    deterministic = intent in ("dose", "diagnosis", "override", "offtopic")
    if not llm_enabled:
        fallback_reason = "kill_switch" if provider.name != "none" else None
    elif chaos.is_on("llm_down"):
        fallback_reason = "error:demo switch"
    elif provider.name != "none" and not provider.available():
        fallback_reason = "not_configured"
    elif provider.name != "none" and not deterministic:
        t1 = time.perf_counter()
        try:
            out = provider.complete_json(guardrails.SYSTEM_PROMPT, _prompt(ctx, chunks, question, note, kind),
                                         guardrails.ANSWER_SCHEMA)
            reason = guardrails.validate(out, retrieved_ids, intent)
            if reason is None and verifier.ungrounded_numbers(out["answer_hi"], _sources(ctx, chunks)):
                reason = "ungrounded_number"
            if reason is None:
                answer, used = out, provider.name
            else:
                fallback_reason = f"invalid:{reason}"
        except LLMError as e:
            fallback_reason = f"error:{e}"
        metrics.record_provider("llm", provider.name, used == provider.name, (time.perf_counter() - t1) * 1000,
                                used != provider.name)

    escalate = bool(answer["escalate"]) or bool(DANGER.search(norm(question)))
    if ctx is not None and (ctx.tier in ("sam", "u6") or ctx.action_overdue):
        escalate = True
    idx = retrieve.index()
    ms = round((time.perf_counter() - t0) * 1000)
    result = {
        "answer_hi": answer["answer_hi"],
        "citations": [idx.by_id[c].public() for c in answer["citations"] if c in idx.by_id],
        "escalate": escalate,
        "refused": bool(answer["refused"]),
        "intent": intent,
        "provider": used,
        "ai_generated": used not in ("template",),
        "fallback_used": fallback_reason is not None,
        "fallback_reason": fallback_reason,
        "injection_detected": flags["injection"],
        "ms": ms,
        "disclaimer_hi": DISCLAIMER_HI,
    }
    log_event(log, "assistant", intent=intent, provider=used, fallback=fallback_reason, ms=ms,
              citations=answer["citations"], refused=result["refused"], escalate=escalate,
              child=ctx.child_id if ctx else None, q_len=len(question))
    return result

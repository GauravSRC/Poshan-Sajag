"""Per-AWC monthly running-cost model. Unit prices are PLACEHOLDERS - verify before quoting."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Prices:
    llm_input_inr_per_1k_tokens: float = 0.10
    llm_output_inr_per_1k_tokens: float = 0.50
    asr_inr_per_minute: float = 0.50
    tts_inr_per_1k_chars: float = 1.50
    hosting_inr_per_month: float = 60_000.0   # shared API + database for `awcs_hosted` centres
    awcs_hosted: int = 5_000


@dataclass(frozen=True)
class Usage:
    questions_per_day: float = 5.0
    input_tokens_per_question: int = 1_500
    output_tokens_per_question: int = 300
    asr_seconds_per_day: float = 60.0
    tts_chars_per_day: float = 600.0
    working_days: int = 25


def estimate(prices: Prices | None = None, usage: Usage | None = None) -> dict[str, Any]:
    p, u = prices or Prices(), usage or Usage()
    d = u.working_days
    lines = {
        "llm": u.questions_per_day * d * (u.input_tokens_per_question * p.llm_input_inr_per_1k_tokens
                                          + u.output_tokens_per_question * p.llm_output_inr_per_1k_tokens) / 1000,
        "asr": u.asr_seconds_per_day * d / 60 * p.asr_inr_per_minute,
        "tts": u.tts_chars_per_day * d / 1000 * p.tts_inr_per_1k_chars,
        "hosting_share": p.hosting_inr_per_month / p.awcs_hosted,
        "rules_linkage_forecaster": 0.0,
    }
    return {
        "currency": "INR",
        "prices_status": "placeholders - verify before quoting",
        "per_awc_per_month": {k: round(v, 2) for k, v in lines.items()},
        "total_per_awc_per_month": round(sum(lines.values()), 2),
        "without_cloud_ai_per_awc_per_month": round(lines["hosting_share"], 2),
        "prices": asdict(p), "usage": asdict(u),
        "note": "Rules, linkage and the forecaster run on our own compute (about zero marginal cost per call). "
                "The LLM assistant and cloud voice are optional; templates and on-device voice are the fallback.",
    }

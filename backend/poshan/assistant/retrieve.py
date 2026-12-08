"""BM25 retrieval over the paraphrased knowledge base (Hindi + English, deterministic, offline)."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from poshan.voice.numparse_hi import norm

KB_DIR = Path(__file__).resolve().parent / "kb"
K1, B = 1.5, 0.75

_STOP = {
    # Hindi function words
    "का", "की", "के", "को", "में", "से", "पर", "है", "हैं", "था", "थी", "थे", "और", "या", "भी", "तो", "ही",
    "यह", "वह", "ये", "वे", "एक", "कि", "जो", "क्या", "क्यों", "कैसे", "कब", "हो", "न", "नहीं", "मैं", "हम",
    "आप", "उस", "इस", "लिए", "तक", "बाद", "साथ", "अब", "कर", "करें", "करना", "किया", "रहा", "रही", "गया", "गई",
    "माना", "जाता", "जाती", "जाते", "होता", "होती", "होते", "कितना", "कितनी", "कितने", "दें", "देना", "लें", "बारे",
    "बताऊं", "बताएं", "बताओ", "उन्हें", "इसे", "उसे", "कैसा", "कैसी", "कौन", "किन", "मिलता", "मिलती", "चाहिए", "जब",
    # English function words
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are", "was", "be", "it", "this", "that",
    "with", "as", "at", "by", "from", "if", "do", "does", "should", "i", "we", "you", "my", "what", "why", "how",
    "when", "not", "can", "give", "much", "many", "about", "tell", "there", "they", "she", "he", "his", "her",
}
_TOKEN = re.compile(r"[ऀ-ॣ०-ॿ]+|[a-z0-9]+(?:-[a-z0-9]+)?")


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(norm(text)) if t not in _STOP and len(t) > 1]


@dataclass
class Chunk:
    id: str
    title: str
    source: str
    url: str
    hi: str
    en: str
    tags: str = ""
    file: str = ""
    terms: Counter[str] = field(default_factory=Counter)

    def public(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "source": self.source, "url": self.url}


def _parse(path: Path) -> list[Chunk]:
    out: list[Chunk] = []
    cur: dict[str, str] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if cur:
                out.append(Chunk(**cur, file=path.name))  # type: ignore[arg-type]
            cid, _, title = line[3:].partition("|")
            cur = {"id": cid.strip(), "title": title.strip(), "source": "", "url": "", "hi": "", "en": "", "tags": ""}
        elif cur is not None:
            key, sep, val = line.partition(":")
            if sep and key.strip() in ("source", "url", "hi", "en", "tags"):
                cur[key.strip()] = val.strip()
    if cur:
        out.append(Chunk(**cur, file=path.name))  # type: ignore[arg-type]
    return out


class Index:
    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        for c in chunks:
            # title and tags count twice: they are short, curated descriptions of the chunk
            c.terms = Counter(tokens(f"{c.title} {c.tags} {c.title} {c.tags} {c.hi} {c.en}"))
        self.by_id = {c.id: c for c in chunks}
        n = len(chunks)
        df: Counter[str] = Counter()
        for c in chunks:
            df.update(set(c.terms))
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self.avgdl = sum(sum(c.terms.values()) for c in chunks) / max(1, n)

    def score(self, query: str) -> list[tuple[float, Chunk]]:
        q = tokens(query)
        scored = []
        for c in self.chunks:
            dl = sum(c.terms.values())
            s = 0.0
            for t in q:
                f = c.terms.get(t, 0)
                if f:
                    s += self.idf[t] * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / self.avgdl))
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: (-x[0], x[1].id))
        return scored

    def search(self, query: str, k: int = 4, min_score: float = 0.0) -> list[tuple[float, Chunk]]:
        return [(round(s, 3), c) for s, c in self.score(query)[:k] if s > min_score]


@cache
def index() -> Index:
    chunks: list[Chunk] = []
    for p in sorted(KB_DIR.glob("*.md")):
        chunks.extend(_parse(p))
    ids = [c.id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate knowledge-base chunk id")
    return Index(chunks)

"""Bounded in-memory TTS cache keyed by a hash of (model, speaker, text). The browser also keeps the clips
in the Cache API, so repeat phrases cost nothing on either side."""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict

MAX_BYTES = 8 * 2**20
MAX_ITEMS = 128

_lock = threading.Lock()
_items: OrderedDict[str, bytes] = OrderedDict()
_size = 0
stats = {"hits": 0, "misses": 0}


def key(text: str, model: str, speaker: str) -> str:
    return hashlib.sha256(f"{model}|{speaker}|{text.strip()}".encode()).hexdigest()[:32]


def get(k: str) -> bytes | None:
    with _lock:
        v = _items.get(k)
        if v is None:
            stats["misses"] += 1
            return None
        _items.move_to_end(k)
        stats["hits"] += 1
        return v


def put(k: str, audio: bytes) -> None:
    global _size
    if len(audio) > MAX_BYTES // 4:
        return
    with _lock:
        if k in _items:
            return
        _items[k] = audio
        _size += len(audio)
        while _size > MAX_BYTES or len(_items) > MAX_ITEMS:
            _, old = _items.popitem(last=False)
            _size -= len(old)


def clear() -> None:
    global _size
    with _lock:
        _items.clear()
        _size = 0
        stats.update(hits=0, misses=0)


def info() -> dict[str, int]:
    with _lock:
        return {"items": len(_items), "bytes": _size, **stats}

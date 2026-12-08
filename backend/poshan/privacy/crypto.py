"""Identity fields (names, phone hash) are encrypted at rest with Fernet (AES-128-CBC + HMAC-SHA256).

IDENTITY_ENC_KEY must be a urlsafe-base64 32-byte key (`Fernet.generate_key()`). When it is unset, a
fixed development key derived from a constant is used and a warning is logged: fine for a synthetic
demo, never for real data. The key fingerprint is stored with the seed so a key change triggers a
re-seed instead of unreadable rows.
"""

from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet

from poshan.core.config import get_settings
from poshan.core.logging import get_logger

log = get_logger("poshan.privacy")
_DEV_SEED = b"poshan-sajag-dev-identity-key (synthetic data only)"


@lru_cache(maxsize=1)
def _key() -> bytes:
    configured = get_settings().identity_enc_key.strip()
    if configured:
        return configured.encode()
    log.warning("IDENTITY_ENC_KEY is not set: using the development key (synthetic data only)")
    return base64.urlsafe_b64encode(hashlib.sha256(_DEV_SEED).digest())


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    return Fernet(_key())


def key_fingerprint() -> str:
    return hashlib.sha256(_key()).hexdigest()[:12]


def is_dev_key() -> bool:
    return not get_settings().identity_enc_key.strip()


def encrypt_json(obj: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).decode("ascii")


def decrypt_json(token: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_fernet().decrypt(token.encode("ascii")).decode("utf-8"))
    return data


def reset_cache() -> None:
    _key.cache_clear()
    _fernet.cache_clear()

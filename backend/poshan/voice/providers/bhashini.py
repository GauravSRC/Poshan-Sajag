"""Bhashini (MeitY ULCA) ASR: fetch the pipeline config (cached for 1 hour), then call the inference endpoint."""

from __future__ import annotations

import base64
import threading
import time
from typing import Any

import httpx

from poshan.core.config import get_settings
from poshan.voice.providers.base import (
    EmptyResult,
    ProviderError,
    http_client,
    raise_for,
    transport_error,
)

CONFIG_URL = "https://meity-auth.ulcacontrib.org/ulca/apis/v0/model/getModelsPipeline"
CONFIG_TTL_S = 3600

_lock = threading.Lock()
_cache: dict[str, Any] = {}


def _pipeline_config() -> dict[str, Any]:
    s = get_settings()
    with _lock:
        if _cache and time.monotonic() - _cache["at"] < CONFIG_TTL_S:
            return dict(_cache["cfg"])
    body = {"pipelineTasks": [{"taskType": "asr", "config": {"language": {"sourceLanguage": "hi"}}}],
            "pipelineRequestConfig": {"pipelineId": s.bhashini_pipeline_id}}
    try:
        with http_client() as c:
            r = c.post(CONFIG_URL, headers={"userID": s.bhashini_user_id, "ulcaApiKey": s.bhashini_ulca_api_key},
                       json=body)
    except httpx.HTTPError as e:
        raise transport_error("bhashini", e) from e
    raise_for(r, "bhashini")
    j = r.json() or {}
    try:
        ep = j["pipelineInferenceAPIEndPoint"]
        cfg = {"url": ep["callbackUrl"], "key_name": ep["inferenceApiKey"]["name"],
               "key_value": ep["inferenceApiKey"]["value"],
               "service_id": j["pipelineResponseConfig"][0]["config"][0]["serviceId"]}
    except (KeyError, IndexError, TypeError) as e:
        raise ProviderError("bhashini: unexpected pipeline config") from e
    with _lock:
        _cache.update(at=time.monotonic(), cfg=cfg)
    return cfg


def clear_cache() -> None:
    with _lock:
        _cache.clear()


class BhashiniASR:
    name = "bhashini"

    def available(self) -> bool:
        s = get_settings()
        return bool(s.bhashini_user_id and s.bhashini_ulca_api_key)

    def transcribe(self, wav: bytes) -> str:
        cfg = _pipeline_config()
        body = {"pipelineTasks": [{"taskType": "asr", "config": {
                    "language": {"sourceLanguage": "hi"}, "serviceId": cfg["service_id"],
                    "audioFormat": "wav", "samplingRate": 16000}}],
                "inputData": {"audio": [{"audioContent": base64.b64encode(wav).decode()}]}}
        try:
            with http_client() as c:
                r = c.post(cfg["url"], headers={cfg["key_name"]: cfg["key_value"]}, json=body)
        except httpx.HTTPError as e:
            raise transport_error("bhashini", e) from e
        if r.status_code in (401, 403):
            clear_cache()  # the inference key may have rotated
        raise_for(r, "bhashini")
        try:
            text = r.json()["pipelineResponse"][0]["output"][0]["source"]
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise ProviderError("bhashini: unexpected response") from e
        if not isinstance(text, str) or not text.strip():
            raise EmptyResult("bhashini: empty transcript")
        return text.strip()

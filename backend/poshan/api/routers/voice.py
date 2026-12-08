"""Voice endpoints: ASR (16 kHz mono WAV -> transcript -> parsed measurement), text parse, TTS, provider status.

Nothing here saves a measurement: the app reads the parsed value back and saves only after the worker
confirms it.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from poshan.api.security import CurrentUser
from poshan.core import ratelimit
from poshan.core.config import get_settings
from poshan.core.schemas import ParseIn, TTSIn
from poshan.voice import service
from poshan.voice.wav import MAX_BYTES, WavError

router = APIRouter(tags=["voice"])


@router.post("/voice/asr")
async def asr(request: Request, user: CurrentUser,
              field: Annotated[Literal["weight", "height", "muac"] | None, Query()] = None) -> dict[str, Any]:
    """Body: `audio/wav`, 16 kHz mono 16-bit PCM, at most 15 s and 1 MB. Tries VOICE_PROVIDER_ORDER; when no
    server provider answers, returns `use_browser: true` so the app falls back to on-device recognition."""
    ratelimit.check("voice", user.id)
    body = await request.body()
    if len(body) > MAX_BYTES:
        raise HTTPException(413, detail="audio larger than 1 MB")
    forced = None
    if "mock" in get_settings().voice_order:
        # demo/testing only: percent-encoded UTF-8, since HTTP headers are ASCII
        forced = unquote(request.headers.get("x-mock-transcript", "")) or None
    try:
        return await run_in_threadpool(service.transcribe, body, field, forced)
    except WavError as e:
        raise HTTPException(422, detail=f"audio must be 16 kHz mono 16-bit WAV, at most 15 s ({e})") from e


@router.post("/voice/parse")
def parse(body: ParseIn, user: CurrentUser) -> dict[str, Any]:
    """Parse a transcript recognised on the device (browser speech recognition)."""
    ratelimit.check("voice", user.id)
    return {"parsed": service.parse_text(body.text, body.field)}


@router.post("/voice/tts", response_model=None)
def tts(body: TTSIn, user: CurrentUser) -> Response:
    """Returns `audio/wav` (cached by text hash), or JSON `{use_browser: true}` when no TTS provider is
    configured, in which case the app speaks with the browser's speechSynthesis (hi-IN)."""
    ratelimit.check("voice", user.id)
    audio, meta = service.synthesize(body.text)
    if audio is None:
        return JSONResponse(meta)
    return Response(audio, media_type="audio/wav",
                    headers={"x-tts-provider": str(meta["provider"]), "x-tts-cache": str(meta.get("cache")),
                             "cache-control": "private, max-age=86400"})


@router.get("/voice/status")
def status(user: CurrentUser) -> dict[str, Any]:
    """Which speech and LLM providers are configured and which answered last (Demo status panel)."""
    return service.status()

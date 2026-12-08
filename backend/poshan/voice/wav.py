"""WAV contract for /voice/asr: 16 kHz, mono, 16-bit PCM, at most 15 seconds and 1 MB.

The browser encodes this itself (frontend/src/lib/voice/wav.ts), so the server needs no ffmpeg.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

SAMPLE_RATE = 16000
MAX_SECONDS = 15.0
MAX_BYTES = 1_000_000


class WavError(ValueError):
    pass


@dataclass
class WavInfo:
    sample_rate: int
    channels: int
    bits: int
    seconds: float


def inspect(data: bytes) -> WavInfo:
    """Validate the contract; raise WavError with a short reason."""
    if len(data) > MAX_BYTES:
        raise WavError("too_large")
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise WavError("not_wav")
    pos, fmt, data_len = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if cid == b"fmt " and size >= 16:
            fmt = struct.unpack("<HHIIHH", data[body:body + 16])
        elif cid == b"data":
            data_len = min(size, len(data) - body)
            break
        pos = body + size + (size & 1)
    if fmt is None or data_len is None:
        raise WavError("not_wav")
    audio_format, channels, rate, _, _, bits = fmt
    if audio_format != 1 or bits != 16:
        raise WavError("not_pcm16")
    if channels != 1:
        raise WavError("not_mono")
    if rate != SAMPLE_RATE:
        raise WavError("not_16khz")
    seconds = data_len / (rate * channels * bits // 8)
    if seconds > MAX_SECONDS + 0.05:
        raise WavError("too_long")
    if seconds < 0.2:
        raise WavError("too_short")
    return WavInfo(rate, channels, bits, round(seconds, 2))


def encode_pcm16(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """Wrap little-endian 16-bit mono PCM in a WAV header."""
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", len(pcm))
    return header + pcm

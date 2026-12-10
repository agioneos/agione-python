"""Audio helpers for the service's format: 16-bit PCM, mono, 24 kHz."""

from __future__ import annotations

import array
import wave
from typing import Iterator, Union
from pathlib import Path

from ._config import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH

BYTES_PER_MS = SAMPLE_RATE * SAMPLE_WIDTH // 1000


def read_wav(path: Union[str, Path]) -> bytes:
    """Read a WAV file that is already PCM16 mono 24 kHz and return its raw PCM.

    Raises:
        ValueError: If the file has another format (convert it first, e.g.
            ``ffmpeg -i in.wav -ac 1 -ar 24000 -sample_fmt s16 out.wav``).
    """
    with wave.open(str(path), "rb") as w:
        got = (w.getframerate(), w.getnchannels(), w.getsampwidth())
        if got != (SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH):
            raise ValueError(f"{path}: expected 24000 Hz mono 16-bit PCM, got {got[0]} Hz, "
                             f"{got[1]} channel(s), {got[2] * 8}-bit")
        return w.readframes(w.getnframes())


def write_wav(path: Union[str, Path], pcm: bytes) -> None:
    """Write PCM16 mono 24 kHz audio (for example the assistant's reply) to a WAV file."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(SAMPLE_WIDTH)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)


def chunks(pcm: bytes, ms: int = 20) -> Iterator[bytes]:
    """Split PCM into ``ms``-millisecond chunks (the last one is zero-padded)."""
    size = max(1, ms) * BYTES_PER_MS
    for start in range(0, len(pcm), size):
        piece = pcm[start:start + size]
        if len(piece) < size:
            piece += b"\x00" * (size - len(piece))
        yield piece


def silence(ms: int) -> bytes:
    """``ms`` milliseconds of silence."""
    return b"\x00" * (max(0, ms) * BYTES_PER_MS)


def duration_ms(pcm: bytes) -> float:
    """Length of PCM audio in milliseconds."""
    return len(pcm) / BYTES_PER_MS


def peak(pcm: bytes) -> int:
    """Largest absolute sample value (0..32768), handy for a simple voice-activity check."""
    if len(pcm) < 2:
        return 0
    samples = array.array("h", pcm[: len(pcm) - len(pcm) % 2])
    return max((abs(s) for s in samples), default=0)

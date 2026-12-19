"""The tool's own decode and resample to what the clients send: 16 kHz mono PCM16."""

import io

import numpy as np
import soundfile
import soxr
from numpy.typing import NDArray

from .clients.stream import SAMPLE_RATE


def to_pcm16_16k(samples: NDArray, rate: float) -> bytes:
    """Mono `(n,)` or `(n, channels)` samples at `rate` Hz as 16 kHz mono PCM16 bytes.

    Signed integers are scaled by their full range and floats are taken as already in
    [-1, 1]. Channels are averaged, then resampled with `soxr`, then clipped to int16.
    """
    if np.issubdtype(samples.dtype, np.signedinteger):
        scaled = samples.astype(np.float64) / (np.iinfo(samples.dtype).max + 1)
    elif np.issubdtype(samples.dtype, np.floating):
        scaled = samples.astype(np.float64)
    else:
        raise ValueError(f"unsupported sample type {samples.dtype}")
    mono = scaled.mean(axis=1) if scaled.ndim == 2 else scaled
    if rate != SAMPLE_RATE:
        mono = soxr.resample(mono, rate, SAMPLE_RATE)
    return np.clip(np.rint(mono * 32768), -32768, 32767).astype("<i2").tobytes()


def decode_to_pcm16_16k(encoded: bytes) -> bytes:
    """An encoded audio file (WAV, FLAC, ...) as 16 kHz mono PCM16 bytes."""
    samples, rate = soundfile.read(io.BytesIO(encoded), dtype="float64", always_2d=True)
    return to_pcm16_16k(samples, rate)

"""Short synthetic audio, generated in memory: PCM16 little-endian, 16 kHz, mono."""

import math
import struct

SAMPLE_RATE = 16000


def tone_pcm(seconds: float, *, hz: float = 440.0, amplitude: float = 0.3) -> bytes:
    """A sine tone of exactly `seconds`."""
    count = round(seconds * SAMPLE_RATE)
    peak = amplitude * 32767
    samples = [round(peak * math.sin(2 * math.pi * hz * i / SAMPLE_RATE)) for i in range(count)]
    return struct.pack(f"<{count}h", *samples)

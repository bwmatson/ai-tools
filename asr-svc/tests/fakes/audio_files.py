"""Audio files for tests that post a recording: mono 16-bit WAV written to a
test's own folder, one second at a time so a long file never sits in memory."""

import wave
from pathlib import Path

import numpy as np
from src.audio.frames import PcmFramer

# `fixtures/audio/two_speakers.flac`: the first speaker's clip is 2.84 s long
# and the second speaker follows.
TWO_SPEAKERS_CHANGE_S = 2.84


def write_wav(path: Path, seconds: int, *, sample_rate: int = 16_000, tone: bool = True) -> Path:
    """A mono WAV of `seconds` seconds, a 220 Hz tone or silence. At 16 kHz the
    decoder passes it through untouched, so its samples are what a backend is fed."""
    t = np.arange(sample_rate) / sample_rate
    second = (
        (8000 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
        if tone
        else np.zeros(sample_rate, dtype=np.int16)
    )
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        for _ in range(seconds):
            w.writeframes(second.tobytes())
    return path


def pcm_chunks(pcm: bytes, ms: int) -> list[bytes]:
    """The audio cut into `ms` pieces the way the service cuts it, the tail last."""
    framer = PcmFramer(ms)
    return [*framer.feed(pcm), *filter(None, [framer.flush()])]

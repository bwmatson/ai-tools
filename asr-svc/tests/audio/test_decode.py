"""Decoding through a real ffmpeg subprocess (asr-streaming-service task 2.2).

The speech clips are the committed fixtures; the format-conversion and
bounded-memory tests synthesise a 44.1 kHz stereo WAV into tmp_path, so the
decoder has to convert, not copy."""

import math
import tracemalloc
import wave
from array import array
from pathlib import Path

import pytest
from src.audio.decode import DecodeError, decode_pcm
from src.audio.frames import SAMPLE_RATE

FIXTURES = Path(__file__).parent.parent / "fixtures" / "audio"
SOURCE_RATE = 44_100
CHUNK_BYTES = 16_000  # 0.5 s of 16 kHz PCM16


def _write_wav(path: Path, seconds: float, *, silent: bool = False) -> Path:
    total = int(seconds * SOURCE_RATE)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SOURCE_RATE)
        written = 0
        while written < total:  # one second at a time keeps the writer's own memory flat
            n = min(SOURCE_RATE, total - written)
            if silent:
                frames = bytes(n * 4)
            else:
                mono = (
                    int(8000 * math.sin(2 * math.pi * 440 * (written + i) / SOURCE_RATE))
                    for i in range(n)
                )
                frames = array("h", (s for m in mono for s in (m, m))).tobytes()
            w.writeframes(frames)
            written += n
    return path


async def _collect(path: Path) -> list[bytes]:
    return [chunk async for chunk in decode_pcm(path, chunk_bytes=CHUNK_BYTES)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("clip", "seconds"),
    [
        ("single_speaker.flac", 2.84),
        ("two_speakers.flac", 6.60),
    ],  # durations from the fixture README
)
async def test_a_fixture_clip_decodes_to_16_khz_mono_pcm16_of_the_right_duration(clip, seconds):
    chunks = await _collect(FIXTURES / clip)

    samples = sum(len(c) for c in chunks) // 2
    assert abs(samples - round(seconds * SAMPLE_RATE)) <= 64
    assert max(max(array("h", c)) for c in chunks if c) > 1000  # speech, not silence


@pytest.mark.asyncio
async def test_a_clip_in_another_format_is_converted_to_16_khz_mono_pcm16(tmp_path):
    clip = _write_wav(tmp_path / "clip.wav", seconds=2.0)

    chunks = await _collect(clip)

    samples = sum(len(c) for c in chunks) // 2
    assert abs(samples - 2 * SAMPLE_RATE) <= 64
    assert any(max(array("h", c)) > 1000 for c in chunks)  # real signal, not zeros


@pytest.mark.asyncio
async def test_a_text_file_raises_the_decode_error(tmp_path):
    text = tmp_path / "notes.txt"
    text.write_text("this is not audio\n" * 50)

    with pytest.raises(DecodeError):
        await _collect(text)


@pytest.mark.asyncio
async def test_decoding_streams_in_bounded_chunks(tmp_path):
    clip = _write_wav(tmp_path / "long.wav", seconds=600, silent=True)
    decoded_bytes = 600 * SAMPLE_RATE * 2  # 19.2 MB

    total = 0
    biggest = 0
    tracemalloc.start()
    try:
        async for chunk in decode_pcm(clip, chunk_bytes=CHUNK_BYTES):
            total += len(chunk)
            biggest = max(biggest, len(chunk))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert biggest <= CHUNK_BYTES
    assert abs(total - decoded_bytes) <= 128
    assert peak < decoded_bytes // 10

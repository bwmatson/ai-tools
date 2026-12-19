"""The backend interfaces and what the fakes do with them
(asr-streaming-service task 2.3)."""

import pytest
from ai_tools_shared.models.asr import DiarizerMode
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from src.backends.base import (
    ActivityChunk,
    AsrBackend,
    AsrStream,
    AsrTextEvent,
    DiarizerBackend,
    DiarizerStream,
    StreamConfig,
)

CONFIG = StreamConfig(latency_ms=560, diarizer_mode=DiarizerMode.low_latency)
CHUNK = bytes(2560)


def _words() -> list[AsrTextEvent]:
    return [
        AsrTextEvent(text="hello", start=0.0, end=0.08),
        AsrTextEvent(text="world", start=0.08, end=0.16),
    ]


def _activity() -> list[ActivityChunk]:
    return [
        ActivityChunk(frame_ms=10, rows=[[0.9, 0.0] + [0.0] * 6] * 8),
        ActivityChunk(frame_ms=10, rows=[[0.0, 0.9] + [0.0] * 6] * 8),
    ]


def test_the_fakes_implement_the_interfaces():
    asr = FakeAsrBackend(_words())
    diarizer = FakeDiarizerBackend(_activity())

    assert isinstance(asr, AsrBackend)
    assert isinstance(diarizer, DiarizerBackend)
    assert isinstance(asr.open_stream(CONFIG), AsrStream)
    assert isinstance(diarizer.open_stream(CONFIG), DiarizerStream)


@pytest.mark.asyncio
async def test_asr_flush_returns_what_was_held_back():
    backend = FakeAsrBackend(_words(), delay_chunks=1)
    stream = backend.open_stream(CONFIG)

    assert await stream.feed(CHUNK) == []
    assert await stream.feed(CHUNK) == [_words()[0]]
    assert await stream.flush() == [_words()[1]]
    assert await stream.flush() == []
    assert backend.chunks_fed == 2


@pytest.mark.asyncio
async def test_diarizer_flush_returns_what_was_held_back():
    backend = FakeDiarizerBackend(_activity(), delay_chunks=1)
    stream = backend.open_stream(CONFIG)

    assert await stream.feed(CHUNK) == []
    assert await stream.feed(CHUNK) == [_activity()[0]]
    assert await stream.flush() == [_activity()[1]]
    assert await stream.flush() == []
    assert backend.chunks_fed == 2


@pytest.mark.asyncio
async def test_a_stream_closed_twice_is_harmless():
    asr_stream = FakeAsrBackend(_words()).open_stream(CONFIG)
    diarizer_stream = FakeDiarizerBackend(_activity()).open_stream(CONFIG)

    for stream in (asr_stream, diarizer_stream):
        await stream.close()
        await stream.close()

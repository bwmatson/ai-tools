"""The Transformers ASR backend's own logic (asr-streaming-service task 6.1):
the latency mapping, the chunk size and the flush, against a fake of the
Nemotron classes written to the model card's call signatures."""

import pytest
from ai_tools_shared.models.asr import DiarizerMode
from fakes.fake_transformers import install_fake_asr
from src.backends.base import StreamConfig
from src.backends.transformers_asr import TransformersAsrBackend

REPO = "nvidia/nemotron-speech-streaming-en-0.6b"
REVISION = "a" * 40
WORDS = ["hello ", "world "]


def _config(latency_ms: int) -> StreamConfig:
    return StreamConfig(latency_ms=latency_ms, diarizer_mode=DiarizerMode.low_latency)


@pytest.fixture
def runtime(monkeypatch):
    return install_fake_asr(monkeypatch, WORDS)


async def _backend() -> TransformersAsrBackend:
    backend = TransformersAsrBackend()
    await backend.load(REPO, REVISION)
    return backend


@pytest.mark.asyncio
async def test_the_model_and_its_processor_load_by_repository_id_and_pinned_revision(runtime):
    await _backend()

    assert runtime.model_loads == [(REPO, REVISION)]
    assert runtime.processor_loads == [(REPO, REVISION)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("requested_ms", "chosen_ms", "lookahead"),
    [(50, 80, 0), (80, 80, 0), (100, 160, 1), (560, 560, 6), (5000, 1120, 13)],
)
async def test_a_latency_rounds_up_to_a_supported_setting_and_sets_its_lookahead(
    runtime, requested_ms, chosen_ms, lookahead
):
    stream = (await _backend()).open_stream(_config(requested_ms))
    try:
        assert stream.latency_ms == chosen_ms
        assert runtime.lookahead_calls[-1] == lookahead
    finally:
        await stream.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("requested_ms", [80, 160, 560, 1120])
async def test_chunks_are_sized_to_the_chosen_setting(runtime, requested_ms):
    stream = (await _backend()).open_stream(_config(requested_ms))
    try:
        # PCM16 at 16 kHz: 32 bytes per millisecond.
        assert stream.chunk_bytes == requested_ms * 32
    finally:
        await stream.close()


@pytest.mark.asyncio
async def test_flush_returns_the_text_the_model_held_back(runtime):
    stream = (await _backend()).open_stream(_config(560))
    try:
        fed = []
        for _ in WORDS:
            fed += await stream.feed(bytes(stream.chunk_bytes))
        tail = await stream.flush()
    finally:
        await stream.close()

    assert "world" not in "".join(event.text for event in fed)
    assert "world" in "".join(event.text for event in tail)
    assert "".join(event.text for event in fed + tail).split() == ["hello", "world"]
    assert all(0 <= event.start <= event.end for event in fed + tail)


@pytest.mark.asyncio
async def test_at_80_ms_every_window_has_exactly_the_samples_the_processor_wants(runtime):
    # The second window of a 0-frame look-ahead starts before the first sample
    # (hop - n_fft // 2 < 0): it is padded, and every chunk has the frames the
    # model requires (the fake model rejects any other count).
    stream = (await _backend()).open_stream(_config(80))
    try:
        events = []
        for _ in range(6):
            events += await stream.feed(bytes(stream.chunk_bytes))
        events += await stream.flush()
    finally:
        await stream.close()

    assert runtime.chunk_frames[0] == 1
    assert len(runtime.chunk_frames) > 3
    assert set(runtime.chunk_frames[1:]) == {8}
    assert "".join(event.text for event in events).split() == ["hello", "world"]


@pytest.mark.asyncio
async def test_two_streams_at_different_latencies_do_not_disturb_each_other(runtime):
    backend = await _backend()
    short = backend.open_stream(_config(80))
    long = backend.open_stream(_config(560))
    heard: dict[str, list] = {"short": [], "long": []}
    try:
        for _ in range(4):
            heard["short"] += await short.feed(bytes(short.chunk_bytes))
            heard["long"] += await long.feed(bytes(long.chunk_bytes))
        heard["short"] += await short.flush()
        heard["long"] += await long.flush()
    finally:
        await short.close()
        await long.close()

    for events in heard.values():
        assert "".join(event.text for event in events).split() == ["hello", "world"]

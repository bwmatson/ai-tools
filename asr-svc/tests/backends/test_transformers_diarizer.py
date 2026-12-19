"""The Transformers diarizer backend's own logic (asr-streaming-service task
6.2): the preset mapping, the speaker cache passed between chunks, the last
chunk's flag, and the model's segment dicts and logits turned into activity
frames — against a fake of the Nemotron classes written to the model card's
call signatures."""

import pytest
from ai_tools_shared.models.asr import DiarizerMode
from fakes.fake_transformers import SPEAKER_COLUMNS, install_fake_diarizer
from src.backends.base import ActivityChunk, StreamConfig, diarizer_mode_for
from src.backends.transformers_diarizer import TransformersDiarizerBackend

REPO = "nvidia/Nemotron-3-Diarization"
REVISION = "b" * 40
# 100 ms of 16 kHz PCM16.
CHUNK = bytes(3200)


async def _backend() -> TransformersDiarizerBackend:
    backend = TransformersDiarizerBackend()
    await backend.load(REPO, REVISION)
    return backend


def _config() -> StreamConfig:
    return StreamConfig(latency_ms=560, diarizer_mode=DiarizerMode.low_latency)


def _rows(chunks: list[ActivityChunk]) -> list[list[bool]]:
    return [[value > 0 for value in row] for chunk in chunks for row in chunk.rows]


@pytest.fixture
def runtime(monkeypatch):
    return install_fake_diarizer(monkeypatch)


@pytest.mark.asyncio
async def test_the_model_and_its_processor_load_by_repository_id_and_pinned_revision(runtime):
    await _backend()

    assert runtime.model_loads == [(REPO, REVISION)]
    assert runtime.processor_loads == [(REPO, REVISION)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("requested_ms", "preset"),
    [
        (100, DiarizerMode.ultra_low_latency),
        (320, DiarizerMode.ultra_low_latency),
        (500, DiarizerMode.very_low_latency),
        (640, DiarizerMode.very_low_latency),
        (1000, DiarizerMode.low_latency),
    ],
)
async def test_a_requested_latency_maps_to_a_preset_the_stream_runs(runtime, requested_ms, preset):
    assert diarizer_mode_for(requested_ms) == preset
    stream = (await _backend()).open_stream(
        StreamConfig(latency_ms=560, diarizer_mode=diarizer_mode_for(requested_ms))
    )
    try:
        assert stream.mode == preset
        assert runtime.modes[-1] == preset.value
    finally:
        await stream.close()


@pytest.mark.asyncio
async def test_logits_become_activity_frames_and_the_speaker_cache_links_the_chunks(runtime):
    stream = (await _backend()).open_stream(_config())
    try:
        chunks = []
        for _ in range(20):
            chunks += await stream.feed(CHUNK)
        chunks += await stream.flush()
    finally:
        await stream.close()

    assert len(runtime.speaker_caches) >= 2
    assert runtime.speaker_caches[0] is None
    assert runtime.speaker_caches[1:] == [
        f"cache-{k}" for k in range(len(runtime.speaker_caches) - 1)
    ]
    assert all(chunk.frame_ms == 10 for chunk in chunks)
    assert all(len(row) == SPEAKER_COLUMNS for chunk in chunks for row in chunk.rows)
    assert _rows(chunks) == runtime.expected_rows()


@pytest.mark.asyncio
async def test_only_the_flush_marks_the_last_chunk_and_only_the_first_call_the_first(runtime):
    stream = (await _backend()).open_stream(_config())
    try:
        for _ in range(20):
            await stream.feed(CHUNK)
        before_flush = len(runtime.processor_calls)
        await stream.flush()
    finally:
        await stream.close()

    calls = runtime.processor_calls
    assert len(calls) > before_flush
    assert [bool(call.get("is_first_audio_chunk")) for call in calls] == [True] + [False] * (
        len(calls) - 1
    )
    assert not any(call.get("is_last_audio_chunk") for call in calls[:before_flush])
    assert calls[-1]["is_last_audio_chunk"] is True


@pytest.mark.asyncio
async def test_a_whole_file_becomes_frames_from_the_segment_dicts(monkeypatch):
    runtime = install_fake_diarizer(
        monkeypatch,
        segments=[
            {"Start": 0.0, "End": 0.05, "Speaker": 0},
            {"Start": 0.03, "End": 0.08, "Speaker": 2},
        ],
    )
    runtime.silent = True

    chunks = await (await _backend()).diarize(bytes(2 * 16_000 * 8 // 100))

    def active(*speakers: int) -> list[bool]:
        return [column in speakers for column in range(SPEAKER_COLUMNS)]

    assert all(chunk.frame_ms == 10 for chunk in chunks)
    assert _rows(chunks) == [active(0)] * 3 + [active(0, 2)] * 2 + [active(2)] * 3

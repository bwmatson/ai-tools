"""The real models on the GPU (asr-streaming-service tasks 9.1 to 9.3): the ASR
and the diarizer load at their pinned revisions, stream the committed clips, and
fit the container's memory. Nothing is faked; the tier-1 tests assume the shapes
asserted here.

Run with `pytest -m e2e` on a host with the GPU and the two revisions in
the environment (`scripts/dev-stack.sh test` exports them)."""

import json
import resource
import time
from pathlib import Path

import huggingface_hub
import pytest
import torch
from ai_tools_shared.models.asr import DiarizerMode
from fakes.audio_files import TWO_SPEAKERS_CHANGE_S, pcm_chunks
from fakes.stream_client import speaker_activity
from src.backends.base import ActivityChunk, StreamConfig

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

MODEL_OUTPUTS = Path(__file__).resolve().parents[2] / "fixtures" / "model_outputs"
CHUNK_MS = 560
# The first speaker's clip is 2.84 s long; the second speaker follows.
SPEAKER_CHANGE_FRAME = round(TWO_SPEAKERS_CHANGE_S * 100)
SPEAKER_COLUMNS = 8


def _config() -> StreamConfig:
    return StreamConfig(latency_ms=CHUNK_MS, diarizer_mode=DiarizerMode.low_latency)


def _text(events) -> str:
    return " ".join(event.text for event in events).lower()


async def test_the_models_are_cached_at_their_pinned_revisions(live_backends, live_settings):
    for repo_id, revision in [
        (live_settings.asr_model_id, live_settings.asr_model_revision),
        (live_settings.asr_diarizer_model_id, live_settings.asr_diarizer_revision),
    ]:
        snapshot = huggingface_hub.snapshot_download(
            repo_id, revision=revision, local_files_only=True
        )
        assert Path(snapshot).name == revision
    assert torch.cuda.is_available()


async def test_the_asr_streams_the_single_speaker_clip_and_flush_releases_the_held_words(
    live_backends, single_speaker_pcm
):
    asr, _ = live_backends
    stream = asr.open_stream(_config())
    fed = []
    try:
        for chunk in pcm_chunks(single_speaker_pcm, CHUNK_MS):
            fed += await stream.feed(chunk)
        flushed = await stream.flush()
    finally:
        await stream.close()

    assert flushed, "the words held back for look-ahead must arrive on flush"
    full = _text(fed + flushed)
    for word in ("managerial", "position"):
        assert word in full
    assert "position" in _text(flushed)


async def test_the_diarizer_streams_the_two_speaker_clip_into_eight_columns_of_10_ms_frames(
    live_backends, two_speakers_pcm, monkeypatch
):
    _, diarizer = live_backends
    stream = diarizer.open_stream(_config())
    try:
        chunks = []
        for chunk in pcm_chunks(two_speakers_pcm, CHUNK_MS):
            chunks += await stream.feed(chunk)
        chunks += await stream.flush()
    finally:
        await stream.close()

    # The model's own segment dicts have no public path out of the backend: spy
    # on the processor call the file route's `diarize` makes.
    segments: list = []
    extract = diarizer._processor.extract_speaker_dict

    def spy(*args, **kwargs):
        result = extract(*args, **kwargs)
        segments.extend(result[0])
        return result

    monkeypatch.setattr(diarizer._processor, "extract_speaker_dict", spy)
    await diarizer.diarize(two_speakers_pcm)

    assert segments
    for segment in segments:
        assert {"Start", "End", "Speaker"} <= set(segment)

    rows = [row for chunk in chunks for row in chunk.rows]
    assert {chunk.frame_ms for chunk in chunks} == {10}
    assert {len(row) for row in rows} == {SPEAKER_COLUMNS}
    _assert_the_tier_1_shape(chunks)
    # The clip is 6.6 s: the frames cover it, give or take the last chunk's padding.
    assert abs(len(rows) - 660) <= 100

    active = [[f for f, row in enumerate(rows) if row[c] > 0] for c in range(SPEAKER_COLUMNS)]
    clear = [c for c in range(SPEAKER_COLUMNS) if len(active[c]) >= 100]
    assert len(clear) == 2, f"active frames per column: {[len(a) for a in active]}"
    first, second = sorted(clear, key=lambda c: active[c][len(active[c]) // 2])
    assert active[first][len(active[first]) // 2] < SPEAKER_CHANGE_FRAME
    assert active[second][len(active[second]) // 2] > SPEAKER_CHANGE_FRAME

    MODEL_OUTPUTS.mkdir(parents=True, exist_ok=True)
    recorded = {
        "preset": DiarizerMode.low_latency.value,
        "chunks": [chunk.model_dump() for chunk in chunks],
        # `chunks` come from the streamed run; the model's segment dicts only
        # come out of the offline `diarize` call.
        "segments_source": "diarize (offline)",
        "segments": segments,
    }
    (MODEL_OUTPUTS / "diarizer_two_speakers.json").write_text(
        json.dumps(recorded, default=float, indent=2) + "\n"
    )


def _assert_the_tier_1_shape(chunks: list[ActivityChunk]) -> None:
    """What the synthetic activity of the tier-1 tests promises: 10 ms frames,
    eight columns, a silent speaker at exactly 0 and a present one above it."""
    synthetic = speaker_activity(1)[0]
    values = {value for chunk in chunks for row in chunk.rows for value in row}
    assert {chunk.frame_ms for chunk in chunks} == {synthetic.frame_ms}
    assert {len(row) for chunk in chunks for row in chunk.rows} == {len(synthetic.rows[0])}
    assert 0.0 in values
    assert all(0.0 <= value <= 1.0 for value in values)
    assert not any(0.0 < value <= 0.5 for value in values)


async def test_both_models_resident_fit_the_container_and_the_timings_are_recorded(
    live_backends, two_speakers_pcm, container_memory_limit, record_property
):
    asr, diarizer = live_backends
    asr_stream, diarizer_stream = asr.open_stream(_config()), diarizer.open_stream(_config())
    asr_ms, diarizer_ms = [], []
    try:
        for chunk in pcm_chunks(two_speakers_pcm, CHUNK_MS):
            started = time.perf_counter()
            await asr_stream.feed(chunk)
            asr_ms.append((time.perf_counter() - started) * 1000)
            started = time.perf_counter()
            await diarizer_stream.feed(chunk)
            diarizer_ms.append((time.perf_counter() - started) * 1000)
        started = time.perf_counter()
        await asr_stream.flush()
        asr_flush_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        await diarizer_stream.flush()
        diarizer_flush_ms = (time.perf_counter() - started) * 1000
    finally:
        await asr_stream.close()
        await diarizer_stream.close()

    gpu_peak = torch.cuda.max_memory_reserved()
    # ru_maxrss is KiB on Linux. `from_pretrained` reads the weights on the CPU
    # before moving them, so host memory is what the container's `mem_limit` caps.
    host_peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    timings = {
        "asr_chunk_ms": [round(ms, 1) for ms in asr_ms],
        "diarizer_chunk_ms": [round(ms, 1) for ms in diarizer_ms],
        "asr_flush_ms": round(asr_flush_ms, 1),
        "diarizer_flush_ms": round(diarizer_flush_ms, 1),
        "gpu_peak_reserved_bytes": gpu_peak,
        "host_peak_rss_bytes": host_peak,
    }
    for name, value in timings.items():
        record_property(name, value)
    print(f"asr-svc timings (recorded, not asserted): {json.dumps(timings)}")

    assert 0 < host_peak < container_memory_limit
    assert 0 < gpu_peak < torch.cuda.get_device_properties(0).total_memory

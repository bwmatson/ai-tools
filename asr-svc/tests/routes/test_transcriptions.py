"""`POST /v1/audio/transcriptions` (asr-streaming-service tasks 7.1 and 7.2).

Real ffmpeg decodes real WAV files written into the test's folder; the fake
backends stand in for the models. A two-speaker run is two ASR words, the
first over speaker column 0 and the second over column 1."""

import asyncio

import pytest
from ai_tools_shared.models.asr import DiarizerMode, StartedEvent
from fakes.audio_files import write_wav
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import START, receive_event, speaker_activity, speech, words
from fastapi.testclient import TestClient
from src.audio.decode import decode_pcm

URL = "/v1/audio/transcriptions"
SAMPLE_RATE = 16_000


def _two_speakers() -> tuple[FakeAsrBackend, FakeDiarizerBackend]:
    return (
        FakeAsrBackend(words("hello", "world")),
        FakeDiarizerBackend(speaker_activity(1, column=0) + speaker_activity(1, column=1)),
    )


def _post(client, headers, path, *, response_format="json", model="asr"):
    with path.open("rb") as f:
        return client.post(
            URL,
            headers=headers,
            files={"file": (path.name, f, "application/octet-stream")},
            data={"model": model, "response_format": response_format},
        )


def test_json_gives_the_full_transcript(build_app, auth_headers, tmp_path):
    asr, diarizer = _two_speakers()
    wav = write_wav(tmp_path / "two.wav", 2)
    with TestClient(build_app(asr, diarizer)) as client:
        response = _post(client, auth_headers, wav)

    assert response.status_code == 200
    assert response.json() == {"text": "hello world"}


def test_verbose_json_has_segments_with_times_and_speakers_and_the_duration(
    build_app, auth_headers, tmp_path
):
    asr, diarizer = _two_speakers()
    wav = write_wav(tmp_path / "two.wav", 2)
    with TestClient(build_app(asr, diarizer)) as client:
        response = _post(client, auth_headers, wav, response_format="verbose_json")

    body = response.json()
    assert response.status_code == 200
    assert body["text"] == "hello world"
    assert body["duration"] == pytest.approx(2.0, abs=0.05)
    assert [(s["start"], s["end"], s["text"], s["speaker"]) for s in body["segments"]] == [
        (0.0, 0.56, "hello", "speaker_0"),
        (0.56, 1.12, "world", "speaker_1"),
    ]


def test_text_is_the_transcript_as_plain_text(build_app, auth_headers, tmp_path):
    asr, diarizer = _two_speakers()
    wav = write_wav(tmp_path / "two.wav", 2)
    with TestClient(build_app(asr, diarizer)) as client:
        response = _post(client, auth_headers, wav, response_format="text")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text.strip() == "hello world"


def test_a_file_opens_the_asr_at_its_highest_latency_and_runs_the_diarizer_offline(
    build_app, auth_headers, tmp_path
):
    asr, diarizer = _two_speakers()
    wav = write_wav(tmp_path / "two.wav", 2)
    with TestClient(build_app(asr, diarizer)) as client:
        _post(client, auth_headers, wav)

    assert [c.latency_ms for c in asr.configs] == [1120]
    assert asr.configs[0].diarizer_mode == DiarizerMode.offline
    assert diarizer.diarized == [2 * SAMPLE_RATE * 2]
    assert diarizer.streams == []


def test_a_ten_minute_file_reaches_the_backend_in_order_in_chunks_no_larger_than_configured(
    build_app, auth_headers, tmp_path
):
    chunk_ms = 560
    chunk_bytes = SAMPLE_RATE * chunk_ms // 1000 * 2
    wav = write_wav(tmp_path / "long.wav", 600, sample_rate=8_000)
    expected = _decoded(wav)
    asr, diarizer = _two_speakers()
    with TestClient(build_app(asr, diarizer, asr_file_chunk_ms=chunk_ms)) as client:
        response = _post(client, auth_headers, wav)

    fed = asr.streams[0].pcm_fed
    assert response.status_code == 200
    assert len(expected) == 600 * SAMPLE_RATE * 2
    assert max(len(chunk) for chunk in fed) <= chunk_bytes
    assert len(fed) >= len(expected) // chunk_bytes
    # Whatever follows the audio (silence to drain the model) is not the audio.
    assert b"".join(fed)[: len(expected)] == expected


def _decoded(path) -> bytes:
    async def read() -> bytes:
        return b"".join([c async for c in decode_pcm(path, chunk_bytes=1 << 20)])

    return asyncio.run(read())


def test_a_text_file_gives_400_with_a_message_and_starts_no_model_run(
    build_app, auth_headers, tmp_path
):
    note = tmp_path / "note.txt"
    note.write_text("this is not audio")
    asr, diarizer = _two_speakers()
    with TestClient(build_app(asr, diarizer)) as client:
        response = _post(client, auth_headers, note)

    assert response.status_code == 400
    assert "decode" in response.text.lower()
    assert diarizer.diarized == []


def test_an_unsupported_response_format_gives_400_and_starts_no_model_run(
    build_app, auth_headers, tmp_path
):
    wav = write_wav(tmp_path / "two.wav", 2)
    asr, diarizer = _two_speakers()
    with TestClient(build_app(asr, diarizer)) as client:
        response = _post(client, auth_headers, wav, response_format="srt")

    assert response.status_code == 400
    assert asr.streams == []
    assert diarizer.diarized == []


def test_a_two_hour_file_with_a_one_hour_maximum_gives_413_and_never_opens_the_backend(
    build_app, auth_headers, tmp_path
):
    wav = write_wav(tmp_path / "long.wav", 2 * 3600, sample_rate=2_000, tone=False)
    asr, diarizer = _two_speakers()
    with TestClient(build_app(asr, diarizer, asr_max_file_s=3600)) as client:
        response = _post(client, auth_headers, wav)

    assert response.status_code == 413
    assert asr.streams == []
    assert diarizer.diarized == []


def test_no_free_slot_gives_429_and_starts_no_model_run(build_app, auth_headers, tmp_path):
    wav = write_wav(tmp_path / "two.wav", 2)
    asr, diarizer = _two_speakers()
    with TestClient(build_app(asr, diarizer, asr_max_live_sessions=1)) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            assert isinstance(receive_event(ws), StartedEvent)
            ws.send_bytes(speech())
            response = _post(client, auth_headers, wav)
            ws.send_json({"type": "cancel"})

    assert response.status_code == 429
    assert len(asr.streams) == 1  # the live session's
    assert diarizer.diarized == []


def test_a_file_job_frees_its_slot_whether_it_succeeds_or_is_refused(
    build_app, auth_headers, tmp_path
):
    wav = write_wav(tmp_path / "two.wav", 2)
    note = tmp_path / "note.txt"
    note.write_text("this is not audio")
    asr, diarizer = _two_speakers()
    with TestClient(build_app(asr, diarizer, asr_max_live_sessions=1)) as client:
        refused = _post(client, auth_headers, note)
        first = _post(client, auth_headers, wav)
        second = _post(client, auth_headers, wav)
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            live = receive_event(ws)
            ws.send_json({"type": "cancel"})

    assert refused.status_code == 400
    assert first.status_code == 200
    assert second.status_code == 200
    assert isinstance(live, StartedEvent)

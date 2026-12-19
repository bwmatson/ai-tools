"""Speaker labels through the session: the end-of-session flush and a failing
diarizer (asr-streaming-service task 5.4)."""

from ai_tools_shared.models.asr import (
    CloseCode,
    DoneEvent,
    ErrorEvent,
    FinalEvent,
    PartialEvent,
    StartedEvent,
)
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import (
    CHUNK_MS,
    START,
    collect,
    receive_event,
    silence,
    speaker_activity,
    speech,
)
from fastapi.testclient import TestClient
from src.backends.base import ActivityChunk, AsrTextEvent


def _activity(column: int) -> ActivityChunk:
    return speaker_activity(1, column)[0]


def _feed_until_closed(app, headers, chunks: int):
    """Stream `chunks` of speech and return the events and close code, then
    open a second connection and return what it receives first."""
    with TestClient(app) as client:
        with client.websocket_connect("/v1/stream", headers=headers) as ws:
            ws.send_json(START)
            receive_event(ws)
            for _ in range(chunks):
                ws.send_bytes(speech())
            events, code = collect(ws)

        with client.websocket_connect("/v1/stream", headers=headers) as ws:
            ws.send_json(START)
            second = receive_event(ws)
            ws.send_json({"type": "cancel"})
    return events, code, second


def test_the_flush_labels_the_last_final_and_done_counts_the_speakers_seen(build_app, auth_headers):
    # Two utterances split by a pause. The diarizer holds all its output back
    # until the flush, so neither final can be labelled before `end`.
    chunk_s = CHUNK_MS / 1000
    asr = FakeAsrBackend(
        [
            AsrTextEvent(text="one", start=0.0, end=chunk_s),
            AsrTextEvent(text="two", start=3 * chunk_s, end=4 * chunk_s),
        ],
        release_at=[1, 4],
    )
    diarizer = FakeDiarizerBackend(
        [_activity(0), _activity(0), _activity(0), _activity(1)], delay_chunks=10
    )
    app = build_app(asr, diarizer, asr_max_live_sessions=1)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        ws.send_json(START)
        receive_event(ws)
        for pcm in (speech(), silence(), silence(), speech()):
            ws.send_bytes(pcm)
        ws.send_json({"type": "end"})
        events, code = collect(ws)

    assert [e.speaker for e in events if isinstance(e, FinalEvent)] == ["speaker_0", "speaker_1"]
    assert all(e.speaker is None for e in events if isinstance(e, PartialEvent))
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].speakers == 2
    assert code == CloseCode.normal


def test_a_diarizer_that_raises_ends_the_session_with_an_error_and_frees_the_slot(
    build_app, auth_headers
):
    asr = FakeAsrBackend([AsrTextEvent(text="hi", start=0.0, end=0.5)])
    diarizer = FakeDiarizerBackend(speaker_activity(5), fail_on_chunk=3)
    app = build_app(asr, diarizer, asr_max_live_sessions=1)

    events, code, second = _feed_until_closed(app, auth_headers, chunks=3)

    assert any(isinstance(e, ErrorEvent) for e in events)
    assert code == CloseCode.internal_error
    assert isinstance(second, StartedEvent)


def test_diarizer_output_the_merger_refuses_ends_the_session_like_a_raise(build_app, auth_headers):
    # A revision from frame 500 when the diarizer has produced only 56 frames.
    revision = ActivityChunk(frame_ms=10, rows=speaker_activity(1)[0].rows, start_frame=500)
    asr = FakeAsrBackend([AsrTextEvent(text="hi", start=0.0, end=0.5)])
    app = build_app(asr, FakeDiarizerBackend([revision]), asr_max_live_sessions=1)

    events, code, second = _feed_until_closed(app, auth_headers, chunks=1)

    assert any(isinstance(e, ErrorEvent) for e in events)
    assert code == CloseCode.internal_error
    assert isinstance(second, StartedEvent)

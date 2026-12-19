"""The streaming session: start, events, end and cancel, and a pause
(asr-streaming-service tasks 3.1, 3.2, 3.5).

Driven over a WebSocket through Starlette's test client with the fake backends
and the fake clock injected through the app factory, so the state machine is
exercised the way a client sees it."""

import threading
from contextlib import contextmanager

import pytest
from ai_tools_shared.models.asr import (
    CloseCode,
    DiarizerMode,
    DoneEvent,
    ErrorEvent,
    EventType,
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
    speaker_zero_activity,
    speech,
    words,
)
from fastapi.testclient import TestClient

BYTES_PER_MS = 32  # 16 kHz mono PCM16


def _app(build_app, asr_words=("hello", "world"), **asr_kwargs):
    asr = FakeAsrBackend(words(*asr_words), **asr_kwargs)
    diarizer = FakeDiarizerBackend(speaker_zero_activity(10))
    return build_app(asr, diarizer, asr_max_live_sessions=1), asr, diarizer


@contextmanager
def _session(app, headers):
    with TestClient(app) as client, client.websocket_connect("/v1/stream", headers=headers) as ws:
        yield client, ws


def _types(events) -> list[EventType]:
    """The event types in order, without `closing`, which is announced on every
    way out of the stream and not what these tests are about."""
    return [e.type for e in events if e.type != EventType.closing]


def test_a_valid_start_is_acknowledged_with_the_rounded_latency(build_app, auth_headers):
    app, _, _ = _app(build_app)
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(START)  # asks for 300 ms
        started = receive_event(ws)
        ws.send_json({"type": "cancel"})

    assert isinstance(started, StartedEvent)
    assert started.latency_ms == 560


@pytest.mark.parametrize(
    ("latency_ms", "mode"),
    [
        (300, DiarizerMode.ultra_low_latency),
        (320, DiarizerMode.ultra_low_latency),
        (640, DiarizerMode.very_low_latency),
        (641, DiarizerMode.low_latency),
    ],
)
def test_start_reports_the_diarizer_preset_for_the_requested_latency(
    build_app, auth_headers, latency_ms, mode
):
    app, _, diarizer = _app(build_app)
    with _session(app, auth_headers) as (client, ws):
        ws.send_json({**START, "latency_ms": latency_ms})
        started = receive_event(ws)
        ws.send_json({"type": "cancel"})

    assert isinstance(started, StartedEvent)
    assert started.diarizer_mode == mode
    # The preset the diarizer runs is the one announced, not one re-derived
    # from the ASR setting the latency was rounded up to.
    assert [config.diarizer_mode for config in diarizer.configs] == [mode]


@pytest.mark.parametrize("last", [{"type": "end"}, {"type": "cancel"}])
def test_the_slot_is_freed_and_the_other_stream_closed_when_a_close_raises(
    build_app, auth_headers, last
):
    app, asr, diarizer = _app(build_app, close_error=RuntimeError("cuda error"))
    with TestClient(app) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            ws.send_bytes(speech())
            ws.send_json(last)
            collect(ws)

        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            second = receive_event(ws)
            ws.send_json({"type": "cancel"})

    assert isinstance(second, StartedEvent)
    assert diarizer.streams[0].closed


@pytest.mark.parametrize(
    "frame",
    [{"type": "bogus"}, {"type": "end", "extra": 1}, "not json"],
    ids=["type", "field", "text"],
)
def test_a_malformed_message_while_streaming_gets_an_error_and_4400(build_app, auth_headers, frame):
    app, asr, _ = _app(build_app)
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(START)
        receive_event(ws)
        if isinstance(frame, str):
            ws.send_text(frame)
        else:
            ws.send_json(frame)
        events, code = collect(ws)

    assert _types(events) == [EventType.error]
    assert code == CloseCode.bad_start
    assert asr.streams[0].closed


@pytest.mark.parametrize(
    "first_message",
    [
        {"type": "start", "sample_rate": 16000},
        {"type": "start", "sample_rate": 16000, "latency_ms": 300, "langauge": "en"},
        {"type": "end"},
        {"type": "start", "sample_rate": 4000, "latency_ms": 300},
    ],
    ids=["missing-latency", "misspelled-field", "not-a-start", "unsupported-sample-rate"],
)
def test_a_bad_start_gets_an_error_and_4400(build_app, auth_headers, first_message):
    app, asr, _ = _app(build_app)
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(first_message)
        events, code = collect(ws)

    assert _types(events) == [EventType.error]
    assert code == CloseCode.bad_start
    assert asr.streams == []


def test_no_start_within_the_start_timeout_gets_an_error_and_4400(
    build_app, auth_headers, clock, settings
):
    app, _, _ = _app(build_app)
    with _session(app, auth_headers) as (client, ws):
        client.portal.call(clock.until_sleeping)
        client.portal.call(clock.advance, settings.asr_start_timeout_s)
        events, code = collect(ws)

    assert [type(e) for e in events] == [ErrorEvent]
    assert code == CloseCode.bad_start


def test_audio_produces_partial_then_final_events_with_their_intervals(build_app, auth_headers):
    app, _, _ = _app(build_app)
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(START)
        for _ in range(3):
            ws.send_bytes(speech())
        ws.send_json({"type": "end"})
        events, _ = collect(ws)

    assert _types(events) == [
        EventType.started,
        EventType.partial,
        EventType.partial,
        EventType.final,
        EventType.done,
    ]
    first, second = (e for e in events if isinstance(e, PartialEvent))
    assert (first.text, first.start, first.end) == ("hello", 0.0, 0.56)
    assert second.end == 1.12
    assert second.text.endswith("world")
    (final,) = (e for e in events if isinstance(e, FinalEvent))
    assert (final.text, final.start, final.end) == ("hello world", 0.0, 1.12)
    assert final.speaker == "speaker_0"


def test_end_feeds_silence_flushes_both_streams_and_closes_with_the_held_words(
    build_app, auth_headers
):
    delay_ms = 560
    # The script is held far beyond the audio sent: only the flush releases it.
    app, asr, diarizer = _app(build_app, delay_chunks=10, delay_ms=delay_ms)
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(START)
        for _ in range(3):
            ws.send_bytes(speech())
        ws.send_json({"type": "end"})
        events, code = collect(ws)

    assert _types(events)[-2:] == [EventType.final, EventType.done]
    (final,) = (e for e in events if isinstance(e, FinalEvent))
    assert final.text == "hello world"
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].duration_s == pytest.approx(3 * CHUNK_MS / 1000, abs=0.01)
    assert events[-1].speakers == 1
    assert code == CloseCode.normal

    (asr_stream,) = asr.streams
    (diarizer_stream,) = diarizer.streams
    assert asr_stream.flushed
    assert diarizer_stream.flushed
    sent = 3 * CHUNK_MS * BYTES_PER_MS
    fed = b"".join(asr_stream.pcm_fed)
    assert fed[:sent] == b"".join([speech()] * 3)
    assert len(fed) - sent >= delay_ms * BYTES_PER_MS
    assert not any(fed[sent:])


def test_cancel_discards_pending_text_and_frees_the_slot_without_flushing(build_app, auth_headers):
    app, asr, diarizer = _app(build_app, delay_chunks=10)
    with TestClient(app) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            ws.send_bytes(speech())
            ws.send_json({"type": "cancel"})
            events, _ = collect(ws)

        # The first session has ended, so the one slot is free for a second.
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            second = receive_event(ws)
            ws.send_json({"type": "cancel"})

    assert EventType.final not in _types(events)
    assert EventType.done not in _types(events)
    assert isinstance(second, StartedEvent)
    for stream in (asr.streams[0], diarizer.streams[0]):
        assert not stream.flushed
        assert stream.closed


@pytest.mark.parametrize("last", [{"type": "end"}, {"type": "cancel"}])
def test_the_slot_is_free_when_the_close_frame_is_seen_not_after_the_streams_close(
    build_app, auth_headers, last
):
    gate = threading.Event()
    app, asr, _ = _app(build_app, close_gate=gate)
    try:
        with TestClient(app) as client:
            with client.websocket_connect("/v1/stream", headers=auth_headers) as first:
                first.send_json(START)
                first.send_bytes(speech())
                first.send_json(last)
                collect(first)
                # The first session's streams are still closing.
                assert not asr.streams[0].closed

                with client.websocket_connect("/v1/stream", headers=auth_headers) as second:
                    second.send_json(START)
                    started = receive_event(second)
                    second.send_json({"type": "cancel"})
                    gate.set()
    finally:
        gate.set()

    assert isinstance(started, StartedEvent)


def test_a_dropped_socket_discards_pending_text_and_frees_the_slot(build_app, auth_headers):
    app, asr, diarizer = _app(build_app, delay_chunks=10)
    with TestClient(app) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            ws.send_bytes(speech())
            ws.close(1001)

        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            second = receive_event(ws)
            ws.send_json({"type": "cancel"})

    assert isinstance(second, StartedEvent)
    for stream in (asr.streams[0], diarizer.streams[0]):
        assert not stream.flushed
        assert stream.closed


def test_a_diarizer_that_fails_to_open_does_not_leak_the_asr_stream(build_app, auth_headers):
    class FailingDiarizer(FakeDiarizerBackend):
        def open_stream(self, config):
            raise RuntimeError("cannot open")

    asr = FakeAsrBackend(words("hello"))
    app = build_app(asr, FailingDiarizer([]), asr_max_live_sessions=1)
    with pytest.raises(RuntimeError, match="cannot open"):
        with _session(app, auth_headers) as (client, ws):
            ws.send_json(START)
            ws.receive()

    assert asr.streams[0].closed


def test_a_pause_waits_for_the_words_the_model_holds_back(build_app, auth_headers):
    # The model needs 2 s of silence: "late" comes out on the third silent
    # chunk (1.68 s), after the chunk (1.12 s) where a fixed 1 s pause would
    # already have finalized "first". The pause must wait for the model's
    # delay, not split the utterance and leave "late" a final of its own.
    app, _, _ = _app(
        build_app,
        asr_words=("first", "late", "second"),
        release_at=[1, 4, 6],
        delay_ms=2000,
    )
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(START)
        ws.send_bytes(speech())
        for _ in range(4):
            ws.send_bytes(silence())
        ws.send_bytes(speech())
        ws.send_json({"type": "end"})
        events, _ = collect(ws)

    finals = [e for e in events if isinstance(e, FinalEvent)]
    assert [f.text for f in finals] == ["first late", "second"]


def test_a_pause_finalizes_the_utterance_and_leaves_the_stream_open(build_app, auth_headers):
    # "first" is decoded from the first chunk, "second" from the sixth: speech,
    # 2.24 s of silence, speech.
    app, _, _ = _app(build_app, asr_words=("first", "second"), release_at=[1, 6])
    with _session(app, auth_headers) as (client, ws):
        ws.send_json(START)
        ws.send_bytes(speech())
        for _ in range(4):
            ws.send_bytes(silence())
        ws.send_bytes(speech())
        ws.send_json({"type": "end"})
        events, code = collect(ws)

    finals = [e for e in events if isinstance(e, FinalEvent)]
    assert [f.text for f in finals] == ["first", "second"]
    assert len({f.id for f in finals}) == 2
    # The first utterance was finalized at the pause, before the second began,
    # not all at once when the stream ended.
    kinds = _types(events)
    last_partial = len(kinds) - 1 - kinds[::-1].index(EventType.partial)
    assert kinds.index(EventType.final) < last_partial
    assert code == CloseCode.normal

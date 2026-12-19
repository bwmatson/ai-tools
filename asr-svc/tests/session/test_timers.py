"""Idle, speech-idle, maximum-duration and ping timers (asr-streaming-service
tasks 4.1, 4.2), driven by the fake clock through the app factory."""

import pytest
from ai_tools_shared.models.asr import (
    CloseCode,
    ClosingEvent,
    ClosingReason,
    DoneEvent,
    EventType,
    FinalEvent,
    SessionExpiringEvent,
    StartedEvent,
)
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import (
    START,
    collect,
    receive_event,
    settle,
    silence,
    speaker_zero_activity,
    speech,
    until_fed,
    words,
)
from fastapi.testclient import TestClient
from src.session.timers import ping_options

# What a close sends when the model holds two words: the flush releases each as
# a partial, then finalizes the utterance.
_FLUSHED_CLOSE = [
    EventType.closing,
    EventType.partial,
    EventType.partial,
    EventType.final,
    EventType.done,
]


def _app(build_app, **overrides):
    # The script is held back by ten chunks, so any text a session has when it
    # closes comes out of the flush.
    asr = FakeAsrBackend(words("hello", "world"), delay_chunks=10)
    diarizer = FakeDiarizerBackend(speaker_zero_activity(10))
    return build_app(asr, diarizer, **overrides), asr


def _started(client, ws, clock, sleepers=3):
    """Start the session and wait for its timers: transport idle, speech idle
    and maximum duration (two when the speech-idle timer is off)."""
    ws.send_json(START)
    receive_event(ws)
    client.portal.call(clock.until_sleeping, sleepers)


def _closing_reason(events) -> ClosingReason:
    (closing,) = (e for e in events if isinstance(e, ClosingEvent))
    return closing.reason


def test_transport_idle_flushes_then_closes_with_4408(build_app, auth_headers, clock):
    app, asr = _app(build_app)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        _started(client, ws, clock)
        ws.send_bytes(speech())
        until_fed(client, asr, 1)
        client.portal.call(clock.advance, 15)
        events, code = collect(ws)

    assert _closing_reason(events) == ClosingReason.idle
    assert [e.type for e in events] == _FLUSHED_CLOSE
    (final,) = (e for e in events if isinstance(e, FinalEvent))
    assert final.text == "hello world"
    assert code == CloseCode.idle


def test_a_keepalive_resets_the_transport_timer(build_app, auth_headers, clock):
    app, asr = _app(build_app)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        _started(client, ws, clock)
        ws.send_bytes(speech())
        until_fed(client, asr, 1)
        client.portal.call(clock.advance, 10)
        ws.send_json({"type": "keepalive"})
        settle(client)
        # 20 s in, past the 15 s a session without the keepalive would last.
        client.portal.call(clock.advance, 10)
        ws.send_json({"type": "end"})
        events, code = collect(ws)

    assert _closing_reason(events) == ClosingReason.end
    assert code == CloseCode.normal


def test_silent_frames_and_keepalives_close_with_4408_and_no_speech(build_app, auth_headers, clock):
    app, asr = _app(build_app)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        _started(client, ws, clock)
        for _ in range(6):
            ws.send_bytes(silence())
            ws.send_json({"type": "keepalive"})
            settle(client)
            client.portal.call(clock.advance, 10)
        events, code = collect(ws)

    assert _closing_reason(events) == ClosingReason.no_speech
    assert isinstance(events[-1], DoneEvent)
    assert code == CloseCode.idle


def test_a_speech_idle_timeout_of_zero_turns_the_timer_off(build_app, auth_headers, clock):
    app, asr = _app(build_app, asr_speech_idle_timeout_s=0)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        _started(client, ws, clock, sleepers=2)
        for _ in range(12):
            ws.send_bytes(silence())
            ws.send_json({"type": "keepalive"})
            settle(client)
            client.portal.call(clock.advance, 10)
        ws.send_json({"type": "end"})
        events, code = collect(ws)

    assert _closing_reason(events) == ClosingReason.end
    assert code == CloseCode.normal


def test_session_expiring_comes_30_seconds_before_4413_at_the_maximum(
    build_app, auth_headers, clock
):
    app, asr = _app(
        build_app, asr_max_session_s=100, asr_idle_timeout_s=1000, asr_speech_idle_timeout_s=0
    )
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        _started(client, ws, clock, sleepers=2)
        ws.send_bytes(speech())
        until_fed(client, asr, 1)
        client.portal.call(clock.advance, 70)
        expiring = receive_event(ws)
        client.portal.call(clock.advance, 30)
        events, code = collect(ws)

    assert isinstance(expiring, SessionExpiringEvent)
    assert expiring.expires_in_s == 30
    assert _closing_reason(events) == ClosingReason.max_duration
    assert [e.type for e in events] == _FLUSHED_CLOSE
    assert code == CloseCode.max_duration


@pytest.mark.parametrize(("interval", "expected"), [(None, 20), (5, 5)])
def test_the_server_pings_every_interval_and_waits_10_seconds_for_the_answer(
    settings, interval, expected
):
    if interval is not None:
        settings = settings.model_copy(update={"asr_ping_interval_s": interval})

    assert ping_options(settings) == {"ws_ping_interval": expected, "ws_ping_timeout": 10}


def test_a_session_the_transport_drops_after_a_ping_timeout_frees_its_slot(build_app, auth_headers):
    # What uvicorn delivers to the app when a client stops answering pings: a
    # disconnect with code 1011, and no close frame from the client.
    app, _ = _app(build_app, asr_max_live_sessions=1)
    with TestClient(app) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            receive_event(ws)
            ws.close(1011)

        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            second = receive_event(ws)
            ws.send_json({"type": "cancel"})

    assert isinstance(second, StartedEvent)

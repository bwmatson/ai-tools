"""The live-session limit and the throttle (asr-streaming-service task 4.3).

File jobs take their slot from the same `Slots` object the live route uses;
that sharing is tested with the file route."""

from ai_tools_shared.models.asr import (
    CloseCode,
    DoneEvent,
    EventType,
    FinalEvent,
    PartialEvent,
    StartedEvent,
)
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import (
    START,
    collect,
    receive_event,
    settle,
    speaker_zero_activity,
    speech,
    words,
)
from fastapi.testclient import TestClient


def test_a_third_connection_is_refused_and_the_first_two_close_and_free_their_slots(
    build_app, auth_headers, clock
):
    asr = FakeAsrBackend(words("hello"), delay_chunks=10)
    app = build_app(asr, FakeDiarizerBackend(speaker_zero_activity(10)), asr_max_live_sessions=2)
    with TestClient(app) as client:
        with (
            client.websocket_connect("/v1/stream", headers=auth_headers) as first,
            client.websocket_connect("/v1/stream", headers=auth_headers) as second,
        ):
            for ws in (first, second):
                ws.send_json(START)
                assert isinstance(receive_event(ws), StartedEvent)
            with client.websocket_connect("/v1/stream", headers=auth_headers) as third:
                refused = third.receive()
            streams_opened = len(asr.streams)

            # The two sessions are still live: both run to their idle close.
            client.portal.call(clock.until_sleeping, 6)  # three timers each
            client.portal.call(clock.advance, 15)
            closed = [collect(first), collect(second)]

        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            fourth = receive_event(ws)
            ws.send_json({"type": "cancel"})

    assert refused["type"] == "websocket.close"
    assert refused["code"] == CloseCode.capacity
    assert streams_opened == 2
    for events, code in closed:
        assert isinstance(events[-1], DoneEvent)
        assert code == CloseCode.idle
    assert isinstance(fourth, StartedEvent)


CHUNKS = 18  # 10.08 s of audio


def _app(build_app, **overrides):
    texts = [f"w{i}" for i in range(CHUNKS)]
    asr = FakeAsrBackend(words(*texts))
    return build_app(asr, FakeDiarizerBackend(speaker_zero_activity(CHUNKS)), **overrides), asr


def _burst(client, ws, clock, asr) -> int:
    """Send every chunk at once, move the clock until the throttle has let them
    all through, and return how many the backend had been fed before that."""
    for _ in range(CHUNKS):
        ws.send_bytes(speech())
    settle(client)
    fed_at_once = asr.chunks_fed
    # The throttle sleeps on the clock; move it half a second at a time.
    for _ in range(40):
        if asr.chunks_fed == CHUNKS:
            break
        client.portal.call(clock.advance, 0.5)
        settle(client)
    return fed_at_once


def test_ten_seconds_of_audio_sent_in_one_second_is_throttled_and_loses_no_event(
    build_app, auth_headers, clock
):
    app, asr = _app(build_app)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        ws.send_json(START)
        receive_event(ws)
        fed_at_once = _burst(client, ws, clock, asr)
        ws.send_json({"type": "end"})
        events, _ = collect(ws)

    assert fed_at_once < CHUNKS
    assert asr.chunks_fed == CHUNKS
    assert len([e for e in events if isinstance(e, PartialEvent)]) == CHUNKS
    (final,) = (e for e in events if isinstance(e, FinalEvent))
    assert final.text == " ".join(f"w{i}" for i in range(CHUNKS))
    assert events[-1].type == EventType.done


def test_a_quiet_minute_does_not_bank_credit_for_a_burst(build_app, auth_headers, clock):
    app, asr = _app(build_app, asr_speech_idle_timeout_s=0)
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        ws.send_json(START)
        receive_event(ws)
        for _ in range(6):
            ws.send_json({"type": "keepalive"})
            settle(client)
            client.portal.call(clock.advance, 10)
        fed_at_once = _burst(client, ws, clock, asr)
        ws.send_json({"type": "end"})
        collect(ws)

    assert fed_at_once < CHUNKS

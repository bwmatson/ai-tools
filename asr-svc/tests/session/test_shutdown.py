"""The stop signal (asr-streaming-service task 4.4): the step the app's
lifespan runs on shutdown, called directly with sessions open."""

from ai_tools_shared.models.asr import (
    CloseCode,
    ClosingEvent,
    ClosingReason,
    DoneEvent,
    EventType,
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
from src.session.shutdown import going_away


def test_every_open_session_is_told_going_away_flushed_and_closed_with_1001(
    build_app, auth_headers
):
    asr = FakeAsrBackend(words("hello", "world"), delay_chunks=10)
    app = build_app(asr, FakeDiarizerBackend(speaker_zero_activity(10)))
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as first,
        client.websocket_connect("/v1/stream", headers=auth_headers) as second,
    ):
        for ws in (first, second):
            ws.send_json(START)
            receive_event(ws)
            ws.send_bytes(speech())
        settle(client)

        client.portal.call(going_away, app)
        results = [collect(first), collect(second)]

    for events, code in results:
        assert isinstance(events[0], ClosingEvent)
        assert events[0].reason == ClosingReason.going_away
        assert isinstance(events[-1], DoneEvent)
        assert code == CloseCode.going_away
    # The fake's script is shared by both streams, so the first flush takes
    # the text the model was holding back.
    finals = [e for events, _ in results for e in events if e.type == EventType.final]
    assert [f.text for f in finals] == ["hello world"]

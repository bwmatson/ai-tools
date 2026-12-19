"""`/v1/stream` over a real WebSocket (asr-streaming-service task 3.3).

Starlette's test client speaks the WebSocket protocol to the real app with the
fake backends injected, so this runs unmarked in CI. Every message the client
reads is parsed through the shared wire model, not a copy of it."""

import pytest
from ai_tools_shared.models.asr import CloseCode, EventType
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import (
    START,
    collect,
    receive_event,
    speaker_zero_activity,
    speech,
    words,
)
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect


def _backends() -> tuple[FakeAsrBackend, FakeDiarizerBackend]:
    return FakeAsrBackend(words("hello", "world")), FakeDiarizerBackend(speaker_zero_activity(10))


def test_a_missing_or_wrong_key_is_refused_and_no_session_is_created(build_app, auth_headers):
    asr, diarizer = _backends()
    with TestClient(build_app(asr, diarizer)) as client:
        # The route exists and the right key opens a session, so a refusal
        # below is the key's and not a missing route's.
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            assert receive_event(ws).type == EventType.started
            ws.send_json({"type": "cancel"})

        for headers in ({}, {"X-Api-Key": "wrong"}):
            with pytest.raises((WebSocketDisconnect, WebSocketDenialResponse)):
                with client.websocket_connect("/v1/stream", headers=headers):
                    pass

    assert len(asr.streams) == 1
    assert len(diarizer.streams) == 1


def test_every_event_received_parses_as_the_shared_wire_model(build_app, auth_headers):
    asr, diarizer = _backends()
    with TestClient(build_app(asr, diarizer)) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            for _ in range(3):
                ws.send_bytes(speech())
            ws.send_json({"type": "end"})
            events, code = collect(ws)  # parses each through ServerEvent

    kinds = [e.type for e in events]
    assert kinds[0] == EventType.started
    assert kinds[-1] == EventType.done
    assert {EventType.partial, EventType.final} <= set(kinds)
    assert code == CloseCode.normal

"""A live session holds the GPU lease from its start to its end."""

from ai_tools_shared.models.asr import StartedEvent
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import START, collect, receive_event, speaker_zero_activity, words
from fastapi.testclient import TestClient
from src.backends.residency import GpuResidency


class _Recorder:
    def __init__(self) -> None:
        self.moves: list[str] = []

    async def move(self, device: str) -> None:
        self.moves.append(device)


def test_a_session_moves_the_models_to_the_gpu_and_they_leave_after_the_cooldown(
    build_app, auth_headers, clock
):
    app = build_app(
        FakeAsrBackend(words("hello"), delay_chunks=10),
        FakeDiarizerBackend(speaker_zero_activity(10)),
    )
    recorder = _Recorder()
    app.state.residency = GpuResidency(clock, [recorder], device="cuda", idle_s=600)
    with TestClient(app) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            assert isinstance(receive_event(ws), StartedEvent)
            assert recorder.moves == ["cuda"]
            ws.send_json({"type": "cancel"})
            collect(ws)
        client.portal.call(clock.until_sleeping)
        client.portal.call(clock.advance, 600)
    assert recorder.moves == ["cuda", "cpu"]

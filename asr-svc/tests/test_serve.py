"""The server the container runs (asr-streaming-service tasks 4.2, 4.4): the
ping options reach uvicorn, and a stop signal reaches the sessions before the
server closes their connections. Runs a real uvicorn on a free port."""

import asyncio
import json

import pytest
from ai_tools_shared.models.asr import CloseCode, ClosingEvent, ClosingReason, DoneEvent, EventType
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import START, parse_event, speaker_zero_activity, speech, words
from fastapi import FastAPI
from src.serve import build_config, serve
from websockets.asyncio.client import connect


async def _until(condition) -> None:
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met in 5 s")


def test_the_server_is_configured_with_the_ping_options(settings):
    config = build_config(FastAPI(), settings)

    assert config.ws_ping_interval == settings.asr_ping_interval_s
    assert config.ws_ping_timeout == 10


@pytest.mark.asyncio
async def test_a_stopping_server_tells_its_sessions_before_closing_them(
    build_app, settings, api_key
):
    asr = FakeAsrBackend(words("hello", "world"), delay_chunks=10)
    app = build_app(asr, FakeDiarizerBackend(speaker_zero_activity(10)))
    server = serve(app, settings, host="127.0.0.1", port=0, log_level="warning")
    serving = asyncio.create_task(server.serve())
    await _until(lambda: server.started)
    port = server.servers[0].sockets[0].getsockname()[1]

    events = []
    async with connect(
        f"ws://127.0.0.1:{port}/v1/stream", additional_headers={"X-Api-Key": api_key}
    ) as ws:
        await ws.send(json.dumps(START))
        await ws.recv()
        await ws.send(speech())
        await _until(lambda: asr.chunks_fed >= 1)

        server.should_exit = True
        async for message in ws:
            events.append(parse_event(message))
    await serving

    assert [e.type for e in events] == [
        EventType.closing,
        EventType.partial,
        EventType.partial,
        EventType.final,
        EventType.done,
    ]
    assert isinstance(events[0], ClosingEvent)
    assert events[0].reason == ClosingReason.going_away
    assert events[3].text == "hello world"
    assert isinstance(events[-1], DoneEvent)
    assert ws.close_code == CloseCode.going_away

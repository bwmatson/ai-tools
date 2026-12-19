"""What a test needs to drive `/v1/stream` through Starlette's test client:
PCM that a voice-activity check tells from silence, the `start` message,
scripted backends, and a reader that returns every event up to the close.

Audio goes as binary frames and control messages as text frames."""

import asyncio

import numpy as np
from ai_tools_shared.models.asr import ServerEvent
from pydantic import TypeAdapter
from src.backends.base import ActivityChunk, AsrTextEvent
from starlette.testclient import TestClient, WebSocketTestSession

SAMPLE_RATE = 16_000
CHUNK_MS = 560  # the ASR setting a 300 ms request rounds up to
START = {"type": "start", "sample_rate": SAMPLE_RATE, "latency_ms": 300}

_EVENTS = TypeAdapter(ServerEvent)


def speech(ms: int = CHUNK_MS) -> bytes:
    t = np.arange(SAMPLE_RATE * ms // 1000) / SAMPLE_RATE
    return (8000 * np.sin(2 * np.pi * 220 * t)).astype(np.int16).tobytes()


def silence(ms: int = CHUNK_MS) -> bytes:
    return bytes(SAMPLE_RATE * ms // 1000 * 2)


def words(*texts: str) -> list[AsrTextEvent]:
    """One event per text, each covering one chunk."""
    return [
        AsrTextEvent(text=t, start=i * CHUNK_MS / 1000, end=(i + 1) * CHUNK_MS / 1000)
        for i, t in enumerate(texts)
    ]


def speaker_activity(chunks: int, column: int = 0) -> list[ActivityChunk]:
    """Only one of the eight speaker columns is active."""
    row = [0.0] * 8
    row[column] = 0.9
    return [ActivityChunk(frame_ms=10, rows=[row] * (CHUNK_MS // 10)) for _ in range(chunks)]


def speaker_zero_activity(chunks: int) -> list[ActivityChunk]:
    """Only the first of the eight speaker columns is active."""
    return speaker_activity(chunks)


def collect(ws: WebSocketTestSession) -> tuple[list[ServerEvent], int]:
    """Every event until the server closes, and the close code."""
    events: list[ServerEvent] = []
    while True:
        message = ws.receive()
        if message["type"] == "websocket.close":
            return events, message["code"]
        events.append(parse_event(message["text"]))


def parse_event(text: str) -> ServerEvent:
    return _EVENTS.validate_json(text)


def receive_event(ws: WebSocketTestSession) -> ServerEvent:
    return parse_event(ws.receive_text())


async def _yield_to_loop(turns: int) -> None:
    for _ in range(turns):
        await asyncio.sleep(0)


async def _until_fed(backend, chunks: int) -> None:
    for _ in range(10_000):
        if backend.chunks_fed >= chunks:
            return
        await asyncio.sleep(0)
    raise AssertionError(f"fewer than {chunks} chunks fed after 10000 loop turns")


def until_fed(client: TestClient, backend, chunks: int) -> None:
    """Wait until the backend has been fed `chunks` chunks."""
    client.portal.call(_until_fed, backend, chunks)


def settle(client: TestClient, turns: int = 200) -> None:
    """Let the app's loop handle every message already sent, so a test moves
    the fake clock only after the session has seen what came before. For a
    message with nothing to observe (a `keepalive`) and for a wait that ends
    in a blocked state; where a chunk fed can be awaited, use `until_fed`."""
    client.portal.call(_yield_to_loop, turns)

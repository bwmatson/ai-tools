"""A scripted client for `e2e` tests: it speaks `/v1/stream` over a real
WebSocket, as a consumer would, with the wire models from `shared`.

Where `stream_client` drives the app through Starlette's test client, this one
connects to a listening server (the dev stack's, or one a test starts)."""

import asyncio
from collections.abc import Awaitable, Callable

from ai_tools_shared.models.asr import (
    ClientMessage,
    DoneEvent,
    EndMessage,
    FinalEvent,
    RelabelEvent,
    ServerEvent,
    StartMessage,
)
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed

from .audio_files import pcm_chunks
from .stream_client import CHUNK_MS, SAMPLE_RATE, parse_event

# Audio is sent at the pace it was recorded.
Pace = Callable[[float], Awaitable[None]]


def ws_url(http_url: str) -> str:
    """`http://host:port` -> `ws://host:port/v1/stream`."""
    return http_url.replace("http", "ws", 1).rstrip("/") + "/v1/stream"


async def send_message(ws: ClientConnection, message: ClientMessage) -> None:
    await ws.send(message.model_dump_json())


async def start(ws: ClientConnection, *, latency_ms: int = CHUNK_MS) -> ServerEvent:
    """Send `start` and return the service's answer."""
    await send_message(ws, StartMessage(sample_rate=SAMPLE_RATE, latency_ms=latency_ms))
    return parse_event(str(await ws.recv()))


async def send_audio(ws: ClientConnection, pcm: bytes, *, pace: Pace = asyncio.sleep) -> None:
    """The PCM in `CHUNK_MS` frames, each followed by waiting out its length."""
    for chunk in pcm_chunks(pcm, CHUNK_MS):
        await ws.send(chunk)
        await pace(CHUNK_MS / 1000)


async def read_events(ws: ClientConnection) -> list[ServerEvent]:
    """Every event until the server closes the connection, whatever the close
    code: iterating the connection would raise on any code but 1000 and 1001,
    dropping the events already read. Check `ws.close_code` for the code."""
    events: list[ServerEvent] = []
    try:
        while True:
            events.append(parse_event(str(await ws.recv())))
    except ConnectionClosed:
        return events


async def stream_clip(
    ws: ClientConnection, pcm: bytes, *, pace: Pace = asyncio.sleep
) -> list[ServerEvent]:
    """`start`, the clip at real-time pace, `end`; every event, `started` first."""
    started = await start(ws)

    async def send() -> None:
        await send_audio(ws, pcm, pace=pace)
        await send_message(ws, EndMessage())

    _, events = await asyncio.gather(send(), read_events(ws))
    return [started, *events]


def final_speakers(events: list[ServerEvent]) -> dict[int, str]:
    """Each final's label by id, after the `relabel`s a client would apply."""
    # A relabel names an earlier final and replaces its label, whatever order the
    # events come in: finals first, then every relabel to the end of the stream.
    labels = {e.id: e.speaker for e in events if isinstance(e, FinalEvent)}
    for event in events:
        if isinstance(event, RelabelEvent) and event.event_id in labels:
            labels[event.event_id] = event.speaker
    return labels


def describe(events: list[ServerEvent]) -> str:
    """For an assertion message: every final (as sent, and after the relabels),
    the relabels in order, and the `done` event."""
    labels = final_speakers(events)
    rows = [
        f"  id={e.id} {e.start:.2f}-{e.end:.2f} sent={e.speaker} final={labels[e.id]} {e.text!r}"
        for e in events
        if isinstance(e, FinalEvent)
    ]
    relabels = [f"  {e.event_id} -> {e.speaker}" for e in events if isinstance(e, RelabelEvent)]
    done = [e.model_dump_json() for e in events if isinstance(e, DoneEvent)]
    return "\n".join(["finals:", *rows, "relabels:", *relabels, f"done: {done}"])

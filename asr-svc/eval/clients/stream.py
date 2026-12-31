"""The streaming client: one clip through `WS /v1/stream`, timed on an injectable clock."""

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable

from ai_tools_shared.models.asr import (
    CloseCode,
    EndMessage,
    ErrorEvent,
    ServerEvent,
    StartMessage,
)
from pydantic import BaseModel, ConfigDict, TypeAdapter
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

SAMPLE_RATE = 16000
FRAME_S = 0.1
FRAME_BYTES = int(SAMPLE_RATE * FRAME_S) * 2  # PCM16 mono
DEFAULT_LATENCY_MS = 560
# Real (wall-clock, not the injected clock) seconds a stream may take beyond the clip's own
# length at its pace, to its close: the budget guards the real connection, so it ignores `sleep`.
DEFAULT_TAIL_TIMEOUT_S = 120.0
_BYTES_PER_SECOND = SAMPLE_RATE * 2

_server_event = TypeAdapter(ServerEvent)


class Failure(BaseModel):
    """A measurement that did not complete: the HTTP status or WebSocket close code, if any."""

    model_config = ConfigDict(frozen=True)

    code: int | None
    message: str


class TimedEvent(BaseModel):
    """A server event with its arrival on the clip's clock and the seconds of audio sent by then."""

    model_config = ConfigDict(frozen=True)

    event: ServerEvent
    arrival_s: float
    audio_s: float


class StreamResult(BaseModel):
    """What one clip's stream produced. Times are seconds on the injected clock, as read.

    `frame_times_s[i]` is when the frame holding audio `[i * FRAME_S, (i + 1) * FRAME_S)` was sent.
    """

    model_config = ConfigDict(frozen=True)

    events: list[TimedEvent]
    frame_times_s: list[float] = []
    end_sent_s: float | None = None
    pace: float = 1.0
    failure: Failure | None = None


Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


class _Exchange:
    """One stream's two sides, and what has happened on it so far."""

    def __init__(self, clock: Clock, pcm: bytes, pace: float) -> None:
        self.clock, self.pcm, self.pace = clock, pcm, pace
        self.clip_s = len(pcm) / _BYTES_PER_SECOND
        self.events: list[TimedEvent] = []
        self.frame_times: list[float] = []
        self.end_sent: list[float] = []
        self.errors: list[str] = []

    async def read(self, ws: ClientConnection) -> None:
        try:
            async for raw in ws:
                if isinstance(raw, str):
                    self._record(raw)
        except ConnectionClosed:
            return  # the close code is read from the connection

    def _record(self, raw: str) -> None:
        event = _server_event.validate_json(raw)
        audio_s = min(len(self.frame_times) * FRAME_S, self.clip_s)
        self.events.append(TimedEvent(event=event, arrival_s=self.clock(), audio_s=audio_s))
        if isinstance(event, ErrorEvent):
            self.errors.append(event.message)

    async def send(self, ws: ClientConnection, latency_ms: int, sleep: Sleep) -> None:
        try:
            start = StartMessage(sample_rate=SAMPLE_RATE, latency_ms=latency_ms)
            await ws.send(start.model_dump_json())
            await self._send_frames(ws, sleep)
            await ws.send(EndMessage().model_dump_json())
            self.end_sent.append(self.clock())
        except ConnectionClosed:
            return

    async def _send_frames(self, ws: ClientConnection, sleep: Sleep) -> None:
        began = self.clock()
        for i in range(0, len(self.pcm), FRAME_BYTES):
            delay = began + (i // FRAME_BYTES) * FRAME_S / self.pace - self.clock()
            if delay > 0:
                await sleep(delay)
            await ws.send(self.pcm[i : i + FRAME_BYTES])
            self.frame_times.append(self.clock())

    def result(self, failure: Failure | None) -> StreamResult:
        return StreamResult(
            events=self.events,
            frame_times_s=self.frame_times,
            end_sent_s=self.end_sent[0] if self.end_sent else None,
            pace=self.pace,
            failure=failure,
        )


async def _cancel(task: asyncio.Task) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def _converse(
    exchange: _Exchange, ws: ClientConnection, latency_ms: int, sleep: Sleep, budget_s: float
) -> bool:
    """Send and read until the server closes; False if that takes over `budget_s`."""
    reader = asyncio.create_task(exchange.read(ws))
    sender = asyncio.create_task(exchange.send(ws, latency_ms, sleep))
    try:
        async with asyncio.timeout(budget_s):
            await asyncio.wait({reader, sender}, return_when=asyncio.FIRST_COMPLETED)
            if reader.done():
                await _cancel(sender)
            await reader
    except TimeoutError:
        for task in (reader, sender):
            await _cancel(task)
        return False
    return True


def _close_failure(code: int, errors: list[str]) -> Failure | None:
    """What went wrong with a stream that was closed with `code`, if anything."""
    if code == CloseCode.normal and not errors:
        return None
    detail = "; ".join(errors) or f"closed with code {code}"
    return Failure(code=code if code != CloseCode.normal else None, message=detail)


async def stream_clip(
    url: str,
    api_key: str,
    pcm: bytes,
    *,
    pace: float = 1.0,
    latency_ms: int = DEFAULT_LATENCY_MS,
    clock: Clock | None = None,
    sleep: Sleep = asyncio.sleep,
    tail_timeout_s: float = DEFAULT_TAIL_TIMEOUT_S,
) -> StreamResult:
    """`start`, the PCM16 16 kHz mono clip in paced `FRAME_S` frames, `end`; read until the close.

    `url` is the service's base URL (`ASR_EVAL_URL`). An `error` event or a close code other
    than 1000, or a stream still open `tail_timeout_s` after the clip should have
    ended, comes back as `failure`, with the events read so far, never as an exception.
    """
    exchange = _Exchange(clock or time.monotonic, pcm, pace)
    ws_url = "ws" + url.rstrip("/")[4:] + "/v1/stream"
    budget_s = exchange.clip_s / pace + tail_timeout_s
    try:
        async with connect(ws_url, additional_headers={"X-Api-Key": api_key}, max_size=None) as ws:
            if not await _converse(exchange, ws, latency_ms, sleep, budget_s):
                message = f"timed out after {budget_s:g} s"
                return exchange.result(Failure(code=None, message=message))
            code = ws.close_code if ws.close_code is not None else 1006
    except InvalidStatus as error:
        return exchange.result(Failure(code=error.response.status_code, message=str(error)))
    except (InvalidHandshake, OSError, ValueError) as error:
        message = f"{type(error).__name__}: {error}"
        return exchange.result(Failure(code=None, message=message))
    return exchange.result(_close_failure(code, exchange.errors))

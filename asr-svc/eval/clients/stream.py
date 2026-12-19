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
    clock = clock or time.monotonic
    events: list[TimedEvent] = []
    frame_times: list[float] = []
    end_sent: list[float] = []
    errors: list[str] = []
    clip_s = len(pcm) / _BYTES_PER_SECOND
    ws_url = "ws" + url.rstrip("/")[4:] + "/v1/stream"

    async def read(ws: ClientConnection) -> None:
        try:
            async for raw in ws:
                if not isinstance(raw, str):
                    continue
                event = _server_event.validate_json(raw)
                audio_s = min(len(frame_times) * FRAME_S, clip_s)
                events.append(TimedEvent(event=event, arrival_s=clock(), audio_s=audio_s))
                if isinstance(event, ErrorEvent):
                    errors.append(event.message)
        except ConnectionClosed:
            return  # the close code is read from the connection

    async def send(ws: ClientConnection) -> None:
        try:
            start = StartMessage(sample_rate=SAMPLE_RATE, latency_ms=latency_ms)
            await ws.send(start.model_dump_json())
            began = clock()
            for i in range(0, len(pcm), FRAME_BYTES):
                delay = began + (i // FRAME_BYTES) * FRAME_S / pace - clock()
                if delay > 0:
                    await sleep(delay)
                await ws.send(pcm[i : i + FRAME_BYTES])
                frame_times.append(clock())
            await ws.send(EndMessage().model_dump_json())
            end_sent.append(clock())
        except ConnectionClosed:
            return

    def result(failure: Failure | None) -> StreamResult:
        return StreamResult(
            events=events,
            frame_times_s=frame_times,
            end_sent_s=end_sent[0] if end_sent else None,
            pace=pace,
            failure=failure,
        )

    budget_s = clip_s / pace + tail_timeout_s
    try:
        async with connect(ws_url, additional_headers={"X-Api-Key": api_key}, max_size=None) as ws:
            reader = asyncio.create_task(read(ws))
            sender = asyncio.create_task(send(ws))
            try:
                async with asyncio.timeout(budget_s):
                    await asyncio.wait({reader, sender}, return_when=asyncio.FIRST_COMPLETED)
                    if reader.done():
                        sender.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await sender
                    await reader
            except TimeoutError:
                for task in (reader, sender):
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
                return result(Failure(code=None, message=f"timed out after {budget_s:g} s"))
            code = ws.close_code if ws.close_code is not None else 1006
    except InvalidStatus as error:
        return result(Failure(code=error.response.status_code, message=str(error)))
    except (InvalidHandshake, OSError, ValueError) as error:
        return result(Failure(code=None, message=f"{type(error).__name__}: {error}"))
    if code == CloseCode.normal and not errors:
        return result(None)
    detail = "; ".join(errors) or f"closed with code {code}"
    return result(Failure(code=code if code != CloseCode.normal else None, message=detail))

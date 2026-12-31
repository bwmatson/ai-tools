"""One live session: `awaiting_start` → `streaming` → `closing` → `closed`.

Audio arrives as binary frames and control messages as text frames. The slot
is released in a `finally`, so every way out of the session frees it."""

import asyncio
import contextlib
import itertools
import logging
from collections.abc import Awaitable, Callable
from enum import StrEnum

import numpy as np
from ai_tools_shared.models.asr import (
    ClientMessage,
    ClientMessageType,
    CloseCode,
    ClosingEvent,
    ClosingReason,
    DiarizerMode,
    DoneEvent,
    ErrorEvent,
    FinalEvent,
    PartialEvent,
    RelabelEvent,
    ServerEvent,
    StartedEvent,
    StartMessage,
)
from fastapi import WebSocket
from opentelemetry import trace
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from ..audio.frames import (
    SAMPLE_RATE,
    PcmFramer,
    UnsupportedSampleRate,
    drain_chunks,
    pcm_bytes,
)
from ..backends.base import (
    ActivityChunk,
    AsrBackend,
    AsrStream,
    AsrTextEvent,
    DiarizerBackend,
    DiarizerStream,
    StreamConfig,
    diarizer_mode_for,
    round_up_latency,
)
from ..backends.residency import GpuResidency
from ..merge.merger import Merger, join_text
from ..settings import Settings
from .clock import Clock
from .slots import Slots
from .timers import SessionTimers, Signal, Throttle

logger = logging.getLogger(__name__)

# 16-bit RMS above which a chunk counts as speech, and how long a quiet
# stretch must last to end an utterance.
_SPEECH_RMS = 500
_PAUSE_MS = 1000

_CLIENT_MESSAGE = TypeAdapter(ClientMessage)

_CLOSE_CODES = {
    ClosingReason.end: CloseCode.normal,
    ClosingReason.idle: CloseCode.idle,
    ClosingReason.no_speech: CloseCode.idle,
    ClosingReason.max_duration: CloseCode.max_duration,
    ClosingReason.going_away: CloseCode.going_away,
}


class SessionState(StrEnum):
    awaiting_start = "awaiting_start"
    streaming = "streaming"
    closing = "closing"
    closed = "closed"


class _Abandoned(Exception):
    """The client cancelled or its socket dropped: nothing is flushed."""

    def __init__(self, *, cancelled: bool) -> None:
        self.cancelled = cancelled


class _DiarizerFailed(Exception):
    """The diarizer raised mid-session."""


class _Streams(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    asr: AsrStream
    diarizer: DiarizerStream
    framer: PcmFramer
    chunk_ms: int
    diarizer_mode: DiarizerMode


def _is_speech(chunk: bytes) -> bool:
    samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float64)
    return bool(samples.size) and float(np.sqrt(np.mean(samples**2))) > _SPEECH_RMS


class _Inbox:
    """The next frame from the client and the next signal from the timers or a
    shutdown, each waited on until it is taken."""

    def __init__(self, ws: WebSocket, signals: asyncio.Queue[Signal]) -> None:
        self._ws, self._signals = ws, signals
        self._receive: asyncio.Future[dict] | None = None
        self._signal: asyncio.Future[Signal] | None = None

    async def wait(self) -> None:
        """Until at least one of them has arrived."""
        self._receive = self._receive or asyncio.ensure_future(self._ws.receive())
        self._signal = self._signal or asyncio.ensure_future(self._signals.get())
        await asyncio.wait({self._receive, self._signal}, return_when=asyncio.FIRST_COMPLETED)

    def take_message(self) -> dict | None:
        if self._receive is None or not self._receive.done():
            return None
        task, self._receive = self._receive, None
        return task.result()

    def take_signal(self) -> Signal | None:
        if self._signal is None or not self._signal.done():
            return None
        task, self._signal = self._signal, None
        return task.result()

    def cancel(self) -> None:
        # Cancelled, not awaited: a client that is gone has the session
        # cancelled soon, and the close-out must not wait on these.
        for task in (self._receive, self._signal):
            if task is not None:
                task.cancel()


class Session:
    def __init__(
        self,
        ws: WebSocket,
        *,
        settings: Settings,
        asr: AsrBackend,
        diarizer: DiarizerBackend,
        clock: Clock,
        slots: Slots,
        residency: GpuResidency,
    ) -> None:
        self._ws = ws
        self._settings = settings
        self._asr = asr
        self._diarizer = diarizer
        self._clock = clock
        self._slots = slots
        self._holds_slot = False
        self._residency = residency
        self._holds_lease = False
        self.state = SessionState.awaiting_start
        self._streams: _Streams | None = None
        self._opened: list[AsrStream | DiarizerStream] = []
        self._utterance: list[AsrTextEvent] = []
        self._merger: Merger | None = None
        self._final_ids = itertools.count()
        self._silent_ms = 0
        # What the timers and a shutdown tell the session; read on its own task.
        self._signals: asyncio.Queue[Signal] = asyncio.Queue()
        self._timers = SessionTimers(clock, settings, self._signals)
        self._throttle: Throttle | None = None
        self.finished = asyncio.Event()

    def stop(self) -> None:
        """Ask the session to close with `going_away`."""
        self._signals.put_nowait(ClosingReason.going_away)

    async def run(self) -> None:
        try:
            with trace.get_tracer(__name__).start_as_current_span("asr.session"):
                await self._run()
        finally:
            self.finished.set()

    async def _run(self) -> None:
        await self._ws.accept()
        if not self._slots.acquire():
            await self._ws.close(code=CloseCode.capacity)
            return
        self._holds_slot = True
        try:
            start = await self._await_start()
            if start is None:
                return
            if start.max_speakers is not None and not (
                1 <= start.max_speakers <= self._settings.asr_max_speakers
            ):
                await self._refuse(
                    f"max_speakers must be from 1 to {self._settings.asr_max_speakers}"
                )
                return
            await self._residency.acquire()
            self._holds_lease = True
            if not self._open(start):
                await self._refuse("unsupported sample rate")
                return
            self.state = SessionState.streaming
            await self._send(
                StartedEvent(
                    latency_ms=self._streams.chunk_ms,
                    diarizer_mode=self._streams.diarizer_mode,
                )
            )
            self._throttle = Throttle(self._clock, start.sample_rate)
            await self._close_out(await self._stream())
        except _Abandoned as abandoned:
            if abandoned.cancelled:
                await self._close(CloseCode.normal)
        except _DiarizerFailed:
            # Labels are required, so a session without a diarizer ends.
            await self._send(ErrorEvent(message="the diarizer failed"))
            await self._close(CloseCode.internal_error)
        finally:
            self.state = SessionState.closed
            await self._release()

    async def _release(self) -> None:
        """Close both streams and free the slot, each whatever the others do."""
        try:
            for stream in self._opened:
                try:
                    await stream.close()
                except Exception:
                    # The session is over; a failed close is logged, and
                    # must not keep the other stream open or the slot taken.
                    logger.exception("closing a backend stream failed")
        finally:
            if self._holds_lease:
                self._holds_lease = False
                self._residency.release()
            self._free_slot()

    def _free_slot(self) -> None:
        """Give the slot back, once. Called before any close frame goes out, so
        a client that reconnects on seeing the close finds it free, not still
        held while the backend streams shut down."""
        if self._holds_slot:
            self._holds_slot = False
            self._slots.release()

    # -- start ------------------------------------------------------------

    async def _await_start(self) -> StartMessage | None:
        receive = asyncio.ensure_future(self._ws.receive())
        timeout = asyncio.ensure_future(self._clock.sleep(self._settings.asr_start_timeout_s))
        stop = asyncio.ensure_future(self._signals.get())
        try:
            await asyncio.wait({receive, timeout, stop}, return_when=asyncio.FIRST_COMPLETED)
            if stop.done():
                await self._close(CloseCode.going_away)
                return None
            if not receive.done():
                return await self._refuse("no start message arrived in time")
            message = receive.result()
        finally:
            for task in (receive, timeout, stop):
                task.cancel()
            await asyncio.gather(receive, timeout, stop, return_exceptions=True)
        if message["type"] == "websocket.disconnect":
            raise _Abandoned(cancelled=False)
        try:
            start = _CLIENT_MESSAGE.validate_json(message.get("text") or b"")
        except ValidationError:
            return await self._refuse("the first message must be a valid start")
        if not isinstance(start, StartMessage):
            return await self._refuse("the first message must be a start")
        return start

    async def _refuse(self, message: str) -> None:
        await self._send(ErrorEvent(message=message))
        await self._close(CloseCode.bad_start)

    def _open(self, start: StartMessage) -> bool:
        """Open both streams; False, with nothing opened, for a sample rate
        that cannot be resampled."""
        chunk_ms = round_up_latency(start.latency_ms)
        try:
            framer = PcmFramer(chunk_ms, start.sample_rate)
        except UnsupportedSampleRate:
            return False
        diarizer_mode = diarizer_mode_for(start.latency_ms)
        config = StreamConfig(
            latency_ms=chunk_ms, diarizer_mode=diarizer_mode, language=start.language
        )
        # Each stream is recorded as it opens, so a failure opening the second
        # still closes the first.
        asr = self._asr.open_stream(config)
        self._opened.append(asr)
        diarizer = self._diarizer.open_stream(config)
        self._opened.append(diarizer)
        cap = start.max_speakers
        self._merger = Merger(self._settings.asr_max_speakers if cap is None else cap)
        self._streams = _Streams(
            asr=asr,
            diarizer=diarizer,
            framer=framer,
            chunk_ms=chunk_ms,
            diarizer_mode=diarizer_mode,
        )
        return True

    # -- streaming --------------------------------------------------------

    async def _stream(self) -> ClosingReason:
        """Run until the client ends the session or a timer or a shutdown
        does, and say which."""
        self._timers.start()
        inbox = _Inbox(self._ws, self._signals)
        try:
            while True:
                await inbox.wait()
                # A frame already read is handled before a closing reason, so
                # its audio is in the flush.
                if (message := inbox.take_message()) is not None and (
                    reason := await self._handle(message)
                ) is not None:
                    return reason
                if (item := inbox.take_signal()) is not None:
                    if isinstance(item, ClosingReason):
                        return item
                    await self._send(item)
        finally:
            inbox.cancel()
            self._timers.stop()

    async def _handle(self, message: dict) -> ClosingReason | None:
        """One message from the client; the reason to close if it ends the stream."""
        assert self._streams is not None
        assert self._throttle is not None
        if message["type"] == "websocket.disconnect":
            raise _Abandoned(cancelled=False)
        if message.get("bytes") is not None:
            self._timers.reset_transport()
            await self._throttle.admit(message["bytes"])
            for chunk in self._streams.framer.feed(message["bytes"]):
                await self._process(chunk)
            return None
        try:
            control = _CLIENT_MESSAGE.validate_json(message["text"])
        except ValidationError:
            await self._refuse("not a valid client message")
            raise _Abandoned(cancelled=False) from None
        if control.type == ClientMessageType.end:
            return ClosingReason.end
        if control.type == ClientMessageType.cancel:
            raise _Abandoned(cancelled=True)
        if control.type == ClientMessageType.keepalive:
            self._timers.reset_transport()
        return None

    async def _process(self, chunk: bytes) -> None:
        assert self._streams is not None
        await self._feed(chunk)
        if _is_speech(chunk):
            self._timers.speech_heard()
            self._silent_ms = 0
        else:
            self._silent_ms += self._streams.chunk_ms
            # Not before the model has emitted what it holds back, or the last
            # word of the utterance would come out as a final of its own.
            if self._silent_ms >= max(_PAUSE_MS, self._streams.asr.delay_ms):
                await self._finalize()

    async def _feed(self, chunk: bytes) -> None:
        assert self._streams is not None
        await self._ingest(await self._streams.asr.feed(chunk))
        await self._take_activity(lambda: self._streams.diarizer.feed(chunk))

    # -- closing ----------------------------------------------------------

    async def _close_out(self, reason: ClosingReason) -> None:
        assert self._streams is not None
        self.state = SessionState.closing
        await self._send(ClosingEvent(reason=reason))
        framer = self._streams.framer
        tail = framer.flush()
        if tail:
            await self._feed(tail)
        duration_s = framer.samples_fed / SAMPLE_RATE
        trace.get_current_span().set_attributes(
            {"session.closing_reason": reason.value, "audio.duration_s": duration_s}
        )
        silence_chunks = drain_chunks(self._streams.asr.delay_ms, self._streams.chunk_ms)
        for _ in range(silence_chunks):
            await self._feed(bytes(pcm_bytes(self._streams.chunk_ms)))
        await self._ingest(await self._streams.asr.flush())
        await self._take_activity(self._streams.diarizer.flush)
        await self._finalize()
        assert self._merger is not None
        for event in self._merger.flush():
            await self._send(event)
        logger.info(
            "session closed (%s): %.1f s of audio, %d speakers",
            reason.value,
            duration_s,
            self._merger.speakers,
        )
        await self._send(DoneEvent(duration_s=duration_s, speakers=self._merger.speakers))
        await self._close(_CLOSE_CODES[reason])

    # -- events -----------------------------------------------------------

    async def _ingest(self, events: list[AsrTextEvent]) -> None:
        for event in events:
            self._utterance.append(event)
            await self._send(
                PartialEvent(
                    text=self._utterance_text(), start=self._utterance[0].start, end=event.end
                )
            )

    async def _finalize(self) -> None:
        assert self._merger is not None
        if not self._utterance:
            return
        first, last = self._utterance[0], self._utterance[-1]
        text = self._utterance_text()
        self._utterance = []
        for event in self._merger.submit(next(self._final_ids), text, first.start, last.end):
            await self._send(event)

    def _utterance_text(self) -> str:
        return join_text(e.text for e in self._utterance)

    async def _take_activity(self, call: Callable[[], Awaitable[list[ActivityChunk]]]) -> None:
        """Run a diarizer call, pass its output to the merger and send what it
        releases; a diarizer that raises, however it does, ends the session."""
        assert self._merger is not None
        events: list[FinalEvent | RelabelEvent] = []
        try:
            for chunk in await call():
                events += self._merger.add_activity(chunk)
        except Exception:
            # Output the merger refuses is as much a diarizer failure as a raise.
            logger.exception("the diarizer failed")
            raise _DiarizerFailed from None
        for event in events:
            await self._send(event)

    # -- socket -----------------------------------------------------------

    async def _send(self, event: ServerEvent) -> None:
        await self._ws.send_text(event.model_dump_json())

    async def _close(self, code: CloseCode) -> None:
        self._free_slot()
        with contextlib.suppress(RuntimeError):
            await self._ws.close(code=code)

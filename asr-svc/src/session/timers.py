"""The session's timers, the throttle on a client that sends too fast, and the
transport's ping options.

The timers do not act on the session: they put a `ClosingReason` or a
`SessionExpiringEvent` on a queue the session reads, so every send and every
state change stays on the session's own task."""

import asyncio
from collections.abc import Coroutine
from typing import Any

from ai_tools_shared.models.asr import ClosingReason, SessionExpiringEvent

from ..settings import Settings
from .clock import Clock

EXPIRING_LEAD_S = 30
PING_TIMEOUT_S = 10
# How far ahead of real time a client may run before it is held back.
THROTTLE_BURST_S = 5

Signal = ClosingReason | SessionExpiringEvent


def ping_options(settings: Settings) -> dict[str, float]:
    """The WebSocket ping keyword arguments the server runs with."""
    return {"ws_ping_interval": settings.asr_ping_interval_s, "ws_ping_timeout": PING_TIMEOUT_S}


class SessionTimers:
    def __init__(self, clock: Clock, settings: Settings, signals: "asyncio.Queue[Signal]") -> None:
        self._clock = clock
        self._settings = settings
        self._signals = signals
        self._transport: asyncio.Task[None] | None = None
        self._speech: asyncio.Task[None] | None = None
        self._duration: asyncio.Task[None] | None = None

    def start(self) -> None:
        self.reset_transport()
        self.speech_heard()
        self._duration = asyncio.ensure_future(self._run_duration())

    def reset_transport(self) -> None:
        self._transport = self._rearm(
            self._transport, self._fire(self._settings.asr_idle_timeout_s, ClosingReason.idle)
        )

    def speech_heard(self) -> None:
        # A timeout of zero turns the speech-idle timer off.
        if self._settings.asr_speech_idle_timeout_s > 0:
            self._speech = self._rearm(
                self._speech,
                self._fire(self._settings.asr_speech_idle_timeout_s, ClosingReason.no_speech),
            )

    def stop(self) -> None:
        for task in (self._transport, self._speech, self._duration):
            if task is not None:
                task.cancel()

    @staticmethod
    def _rearm(
        old: asyncio.Task[None] | None, coro: Coroutine[Any, Any, None]
    ) -> asyncio.Task[None]:
        if old is not None:
            old.cancel()
        return asyncio.ensure_future(coro)

    async def _fire(self, seconds: float, reason: ClosingReason) -> None:
        await self._clock.sleep(seconds)
        self._signals.put_nowait(reason)

    async def _run_duration(self) -> None:
        maximum = self._settings.asr_max_session_s
        lead = min(EXPIRING_LEAD_S, maximum)
        await self._clock.sleep(maximum - lead)
        self._signals.put_nowait(SessionExpiringEvent(expires_in_s=lead))
        await self._fire(lead, ClosingReason.max_duration)


class Throttle:
    """Holds a client that sends audio further ahead of real time than the burst."""

    def __init__(self, clock: Clock, sample_rate: int) -> None:
        self._clock = clock
        self._sample_rate = sample_rate
        self._started = clock.now()
        self._received_s = 0.0

    async def admit(self, pcm: bytes) -> None:
        # Time the client spent sending nothing is not credit to spend later:
        # it is never more than caught up with real time before this audio.
        self._started = max(self._started, self._clock.now() - self._received_s)
        self._received_s += len(pcm) / 2 / self._sample_rate
        lead = self._received_s - (self._clock.now() - self._started) - THROTTLE_BURST_S
        if lead > 0:
            await self._clock.sleep(lead)

"""Wire models of asr-svc's WebSocket and file routes.

Imported by the service and by any client, so neither side hand-rolls a
message. Closed sets are `StrEnum`s (close codes an `IntEnum`); client messages
and server events are discriminated unions on `type`, exposed as `ClientMessage`
and `ServerEvent` for `pydantic.TypeAdapter`.
"""

from enum import IntEnum, StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class ClientMessageType(StrEnum):
    start = "start"
    end = "end"
    cancel = "cancel"
    keepalive = "keepalive"


class EventType(StrEnum):
    started = "started"
    partial = "partial"
    final = "final"
    relabel = "relabel"
    closing = "closing"
    done = "done"
    session_expiring = "session_expiring"
    error = "error"


class ClosingReason(StrEnum):
    end = "end"
    idle = "idle"
    no_speech = "no_speech"
    max_duration = "max_duration"
    going_away = "going_away"


class ResponseFormat(StrEnum):
    json = "json"
    verbose_json = "verbose_json"
    text = "text"


class DiarizerMode(StrEnum):
    low_latency = "low_latency"
    very_low_latency = "very_low_latency"
    ultra_low_latency = "ultra_low_latency"
    offline = "offline"


class CloseCode(IntEnum):
    normal = 1000
    going_away = 1001
    internal_error = 1011
    bad_start = 4400
    idle = 4408
    max_duration = 4413
    capacity = 4429


class _Wire(BaseModel):
    model_config = ConfigDict(frozen=True)


class _ClientWire(_Wire):
    # A misspelled key must not validate and silently drop: a malformed
    # message is refused.
    model_config = ConfigDict(frozen=True, extra="forbid")


class StartMessage(_ClientWire):
    type: Literal[ClientMessageType.start] = ClientMessageType.start
    sample_rate: int
    latency_ms: int
    language: str | None = None
    max_speakers: int | None = None


class EndMessage(_ClientWire):
    type: Literal[ClientMessageType.end] = ClientMessageType.end


class CancelMessage(_ClientWire):
    type: Literal[ClientMessageType.cancel] = ClientMessageType.cancel


class KeepaliveMessage(_ClientWire):
    type: Literal[ClientMessageType.keepalive] = ClientMessageType.keepalive


class StartedEvent(_Wire):
    """The start acknowledgment: the latency the service will actually use
    (rounded up to a supported setting) and the diarizer preset chosen."""

    type: Literal[EventType.started] = EventType.started
    latency_ms: int
    diarizer_mode: DiarizerMode


class PartialEvent(_Wire):
    type: Literal[EventType.partial] = EventType.partial
    text: str
    start: float
    end: float
    speaker: None = None


class FinalEvent(_Wire):
    type: Literal[EventType.final] = EventType.final
    id: int
    text: str
    start: float
    end: float
    speaker: str


class RelabelEvent(_Wire):
    type: Literal[EventType.relabel] = EventType.relabel
    event_id: int
    speaker: str


class ClosingEvent(_Wire):
    type: Literal[EventType.closing] = EventType.closing
    reason: ClosingReason


class DoneEvent(_Wire):
    type: Literal[EventType.done] = EventType.done
    duration_s: float
    speakers: int


class SessionExpiringEvent(_Wire):
    type: Literal[EventType.session_expiring] = EventType.session_expiring
    expires_in_s: float


class ErrorEvent(_Wire):
    type: Literal[EventType.error] = EventType.error
    message: str


ClientMessage = Annotated[
    StartMessage | EndMessage | CancelMessage | KeepaliveMessage,
    Field(discriminator="type"),
]
ServerEvent = Annotated[
    StartedEvent
    | PartialEvent
    | FinalEvent
    | RelabelEvent
    | ClosingEvent
    | DoneEvent
    | SessionExpiringEvent
    | ErrorEvent,
    Field(discriminator="type"),
]


class ModelInfo(_Wire):
    id: str
    revision: str


class ModelList(_Wire):
    """`GET /v1/models`."""

    object: Literal["list"] = "list"
    data: list[ModelInfo]


class TranscriptionResponse(_Wire):
    """`POST /v1/audio/transcriptions` with `response_format=json`."""

    text: str


class TranscriptSegment(_Wire):
    start: float
    end: float
    text: str
    speaker: str


class VerboseTranscriptionResponse(TranscriptionResponse):
    """`response_format=verbose_json`: the transcript, the audio's duration in
    seconds and its speaker-labelled segments."""

    duration: float
    segments: list[TranscriptSegment]

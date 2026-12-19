"""The two backend interfaces the session, the file route and the fakes share."""

from abc import ABC, abstractmethod

from ai_tools_shared.models.asr import DiarizerMode
from pydantic import BaseModel, ConfigDict

# The supported ASR latencies and the look-ahead (in encoder frames) each one
# means: the model card ties 80, 160, 560 and 1120 ms to 0, 1, 6 and 13 frames.
LOOKAHEAD_TOKENS_BY_LATENCY_MS = {80: 0, 160: 1, 560: 6, 1120: 13}
SUPPORTED_LATENCIES_MS = tuple(LOOKAHEAD_TOKENS_BY_LATENCY_MS)


def round_up_latency(latency_ms: int) -> int:
    """The supported ASR setting at or above a requested latency, the largest
    for a request above them all."""
    return next(
        (ms for ms in SUPPORTED_LATENCIES_MS if ms >= latency_ms), SUPPORTED_LATENCIES_MS[-1]
    )


def diarizer_mode_for(latency_ms: int) -> DiarizerMode:
    """The streaming preset for a requested latency: up to 320 ms the
    ultra-low one, up to 640 ms the very-low one, anything above low."""
    if latency_ms <= 320:
        return DiarizerMode.ultra_low_latency
    if latency_ms <= 640:
        return DiarizerMode.very_low_latency
    return DiarizerMode.low_latency


class StreamConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    latency_ms: int
    # The preset for the latency the client asked for, worked out once by the
    # session: `latency_ms` is already rounded to an ASR setting, which would
    # pick a different preset for some requests.
    diarizer_mode: DiarizerMode
    language: str | None = None


class AsrTextEvent(BaseModel):
    """Text the model produced and the audio interval (seconds) it covers."""

    model_config = ConfigDict(frozen=True)

    text: str
    start: float
    end: float


class ActivityChunk(BaseModel):
    """Per-frame speaker activity: one row per frame, one column per speaker.

    Values are activity in [0, 1] with a silent speaker at exactly 0: the
    merger counts any positive value as a speaker being present, so a backend
    that has probabilities or logits thresholds them before building this."""

    model_config = ConfigDict(frozen=True)

    frame_ms: int
    rows: list[list[float]]
    # Set when the diarizer revises earlier output: the rows replace the
    # frames from this index on, instead of following the last frame.
    start_frame: int | None = None


class AsrStream(ABC):
    @property
    @abstractmethod
    def delay_ms(self) -> int:
        """Audio the model needs after a word before it emits it: the silence
        the session feeds before `flush()`."""

    @abstractmethod
    async def feed(self, pcm: bytes) -> list[AsrTextEvent]: ...

    @abstractmethod
    async def flush(self) -> list[AsrTextEvent]: ...

    @abstractmethod
    async def close(self) -> None: ...


class DiarizerStream(ABC):
    @abstractmethod
    async def feed(self, pcm: bytes) -> list[ActivityChunk]: ...

    @abstractmethod
    async def flush(self) -> list[ActivityChunk]: ...

    @abstractmethod
    async def close(self) -> None: ...


class AsrBackend(ABC):
    @abstractmethod
    async def load(self, repo_id: str, revision: str) -> None: ...

    async def move(self, device: str) -> None:
        """Move the loaded model to `device`. A backend with nothing to move keeps this."""
        return None

    @abstractmethod
    def open_stream(self, config: StreamConfig) -> AsrStream: ...


class DiarizerBackend(ABC):
    @abstractmethod
    async def load(self, repo_id: str, revision: str) -> None: ...

    async def move(self, device: str) -> None:
        """Move the loaded model to `device`. A backend with nothing to move keeps this."""
        return None

    @abstractmethod
    def open_stream(self, config: StreamConfig) -> DiarizerStream: ...

    @abstractmethod
    async def diarize(self, pcm: bytes) -> list[ActivityChunk]: ...

"""Scripted stand-ins for the two backends (asr-streaming-service task 2.5).

An item at index k of the script is released once chunk k + delay_chunks has
been fed, so with `delay_chunks=1` the first chunk yields nothing; whatever is
still held back comes out of `flush()`. `release_at` (1-based chunk numbers,
one per item) replaces that rule where a test needs a gap. `chunks_fed` counts
chunks across streams, and the script is consumed across streams too: a second
stream opened from the same fake continues where the first left off. Each
stream opened is kept in `streams`, recording the PCM it was fed and whether it
was flushed or closed; each `load` is kept in `loaded`, and the config of each
`open_stream` in `configs`; a `close_gate` holds every ASR stream's `close()` until
the test sets it; the byte length of each whole-file `diarize` is kept in
`diarized`."""

import asyncio
import threading

from src.backends.base import (
    ActivityChunk,
    AsrBackend,
    AsrStream,
    AsrTextEvent,
    DiarizerBackend,
    DiarizerStream,
    StreamConfig,
)


class _Script[T]:
    """The script, its release rule and the chunk counter, shared by both fakes."""

    def __init__(self, items: list[T], delay_chunks: int, release_at: list[int] | None) -> None:
        self.items = items
        self._due = release_at or [k + 1 + delay_chunks for k in range(len(items))]
        self._released = 0
        self.chunks_fed = 0

    def feed(self) -> list[T]:
        self.chunks_fed += 1
        return self._take(sum(due <= self.chunks_fed for due in self._due))

    def flush(self) -> list[T]:
        return self._take(len(self.items))

    def _take(self, upto: int) -> list[T]:
        out = self.items[self._released : upto]
        self._released += len(out)
        return out


class _FakeStream[T]:
    def __init__(self, script: _Script[T]) -> None:
        self._script = script
        self.pcm_fed: list[bytes] = []
        self.flushed = False
        self.closed = False

    async def feed(self, pcm: bytes) -> list[T]:
        self.pcm_fed.append(pcm)
        return self._script.feed()

    async def flush(self) -> list[T]:
        self.flushed = True
        return self._script.flush()

    async def close(self) -> None:
        self.closed = True


class _FakeAsrStream(_FakeStream[AsrTextEvent], AsrStream):
    def __init__(
        self,
        script: _Script[AsrTextEvent],
        delay_ms: int,
        close_error: Exception | None,
        close_gate: threading.Event | None,
    ) -> None:
        super().__init__(script)
        self._delay_ms = delay_ms
        self._close_error = close_error
        self._close_gate = close_gate

    async def close(self) -> None:
        if self._close_gate is not None:
            # Off the loop, as a real model's close is, until the test lets it finish.
            await asyncio.to_thread(self._close_gate.wait, 10)
        await super().close()
        if self._close_error is not None:
            raise self._close_error

    @property
    def delay_ms(self) -> int:
        return self._delay_ms


class _FakeDiarizerStream(_FakeStream[ActivityChunk], DiarizerStream):
    def __init__(self, script: _Script[ActivityChunk], fail_on_chunk: int | None) -> None:
        super().__init__(script)
        self._fail_on_chunk = fail_on_chunk

    async def feed(self, pcm: bytes) -> list[ActivityChunk]:
        # `fail_on_chunk` is 1-based and counts chunks across streams.
        if self._fail_on_chunk is not None and self._script.chunks_fed + 1 >= self._fail_on_chunk:
            raise RuntimeError("the diarizer failed")
        return await super().feed(pcm)


class FakeAsrBackend(AsrBackend):
    def __init__(
        self,
        script: list[AsrTextEvent],
        *,
        delay_chunks: int = 0,
        release_at: list[int] | None = None,
        delay_ms: int = 0,
        close_error: Exception | None = None,
        close_gate: threading.Event | None = None,
    ) -> None:
        self._script = _Script(script, delay_chunks, release_at)
        self._delay_ms = delay_ms
        self._close_error = close_error
        self._close_gate = close_gate
        self.streams: list[_FakeAsrStream] = []
        self.configs: list[StreamConfig] = []
        self.loaded: list[tuple[str, str]] = []

    @property
    def chunks_fed(self) -> int:
        return self._script.chunks_fed

    async def load(self, repo_id: str, revision: str) -> None:
        self.loaded.append((repo_id, revision))

    def open_stream(self, config: StreamConfig) -> AsrStream:
        self.configs.append(config)
        stream = _FakeAsrStream(self._script, self._delay_ms, self._close_error, self._close_gate)
        self.streams.append(stream)
        return stream


class FakeDiarizerBackend(DiarizerBackend):
    def __init__(
        self,
        script: list[ActivityChunk],
        *,
        delay_chunks: int = 0,
        fail_on_chunk: int | None = None,
    ) -> None:
        self._script = _Script(script, delay_chunks, None)
        self._fail_on_chunk = fail_on_chunk
        self.streams: list[_FakeDiarizerStream] = []
        self.configs: list[StreamConfig] = []
        self.loaded: list[tuple[str, str]] = []
        self.diarized: list[int] = []

    @property
    def chunks_fed(self) -> int:
        return self._script.chunks_fed

    async def load(self, repo_id: str, revision: str) -> None:
        self.loaded.append((repo_id, revision))

    def open_stream(self, config: StreamConfig) -> DiarizerStream:
        self.configs.append(config)
        stream = _FakeDiarizerStream(self._script, self._fail_on_chunk)
        self.streams.append(stream)
        return stream

    async def diarize(self, pcm: bytes) -> list[ActivityChunk]:
        self.diarized.append(len(pcm))
        return list(self._script.items)

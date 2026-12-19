"""The ASR backend over `NemotronAsrStreamingForRNNT`.

The model streams through `generate(input_features=<iterator>, streamer=...)`
in a thread of its own. A stream feeds that iterator one processed audio chunk
at a time and waits until the model asks for the next one, so the text a chunk
produced is in the streamer's queue when `feed` returns."""

import asyncio
import copy
import queue
import threading

import numpy as np
import torch
import transformers
from transformers import TextIteratorStreamer

from ..audio.frames import SAMPLE_RATE, pcm_bytes
from .base import (
    LOOKAHEAD_TOKENS_BY_LATENCY_MS,
    AsrBackend,
    AsrStream,
    AsrTextEvent,
    StreamConfig,
    round_up_latency,
)
from .runtime import audio_window, drop_before, move_model, pcm16_to_float, torch_device

_FRAME_MS = 80


class TransformersAsrStream(AsrStream):
    def __init__(self, model, processor, latency_ms: int) -> None:
        # `generate` keeps its per-call streaming state in attributes of the
        # model instance, and the weights are shared by the copy: a stream
        # needs a model object of its own, or two sessions overwrite each
        # other's look-ahead and the first to finish ends the other's stream.
        self._model = copy.copy(model)
        # Likewise the look-ahead is set on the processor.
        self._processor = copy.copy(processor)
        self._processor.set_num_lookahead_tokens(LOOKAHEAD_TOKENS_BY_LATENCY_MS[latency_ms])
        self._latency_ms = latency_ms
        self._audio = np.zeros(0, dtype=np.float32)
        self._base = 0  # absolute sample index of `_audio[0]`
        self._mel_frame_idx = 0
        self._processed_end = 0  # absolute sample index the model has been given up to
        self._events_end = 0.0
        self._streamer: TextIteratorStreamer | None = None
        self._chunks: queue.Queue = queue.Queue()
        self._asked = threading.Semaphore(0)
        self._thread: threading.Thread | None = None
        self._error: BaseException | None = None

    @property
    def latency_ms(self) -> int:
        return self._latency_ms

    @property
    def chunk_bytes(self) -> int:
        return pcm_bytes(self._latency_ms)

    @property
    def delay_ms(self) -> int:
        # A word is emitted once the model has seen its look-ahead beyond the chunk it is in.
        return 2 * self._latency_ms - _FRAME_MS

    async def feed(self, pcm: bytes) -> list[AsrTextEvent]:
        return await asyncio.to_thread(self._feed, pcm)

    async def flush(self) -> list[AsrTextEvent]:
        return await asyncio.to_thread(self._flush)

    async def close(self) -> None:
        await asyncio.to_thread(self._finish, raise_error=False)

    # -- everything below runs in a worker thread, one call at a time ------

    def _feed(self, pcm: bytes) -> list[AsrTextEvent]:
        self._audio = np.concatenate([self._audio, pcm16_to_float(pcm)])
        while (chunk := self._next_chunk()) is not None:
            self._push(chunk)
        lookahead_s = (self._latency_ms - _FRAME_MS) / 1000
        return self._drain(max(self._processed_end / SAMPLE_RATE - lookahead_s, 0.0))

    def _flush(self) -> list[AsrTextEvent]:
        self._finish()
        return self._drain((self._base + len(self._audio)) / SAMPLE_RATE)

    def _finish(self, *, raise_error: bool = True) -> None:
        if self._thread is None:
            return
        self._chunks.put(None)
        self._thread.join()
        self._thread = None
        if raise_error and self._error is not None:
            raise self._error

    def _next_chunk(self):
        """The processed features of the next full chunk, or None."""
        p = self._processor
        fe = p.feature_extractor
        if self._thread is None:
            size = p.num_samples_first_audio_chunk
            if len(self._audio) < size:
                return None
            inputs = p(
                self._audio[:size],
                sampling_rate=SAMPLE_RATE,
                is_streaming=True,
                is_first_audio_chunk=True,
                return_tensors="pt",
            ).to(self._model.device, dtype=self._model.dtype)
            self._processed_end = size
            self._mel_frame_idx = p.num_mel_frames_first_audio_chunk
            self._start(inputs)
            return inputs.input_features[:, : p.num_mel_frames_first_audio_chunk, :]
        start = self._mel_frame_idx * fe.hop_length - fe.n_fft // 2
        end = start + p.num_samples_per_audio_chunk
        if self._base + len(self._audio) < end:
            return None
        inputs = p(
            audio_window(self._audio, self._base, start, end),
            sampling_rate=SAMPLE_RATE,
            is_streaming=True,
            is_first_audio_chunk=False,
            return_tensors="pt",
        ).to(self._model.device, dtype=self._model.dtype)
        self._mel_frame_idx += p.num_mel_frames_per_audio_chunk
        self._processed_end = end
        # The next window starts n_fft // 2 before its first frame; nothing earlier is read again.
        keep_from = self._mel_frame_idx * fe.hop_length - fe.n_fft // 2
        self._audio, self._base = drop_before(self._audio, self._base, keep_from)
        return inputs.input_features

    def _start(self, first_inputs) -> None:
        self._streamer = TextIteratorStreamer(self._processor.tokenizer, skip_special_tokens=True)
        self._thread = threading.Thread(
            target=self._generate, args=(first_inputs,), name="asr-generate", daemon=True
        )
        self._thread.start()

    def _generate(self, first_inputs) -> None:
        def features():
            first = True
            while True:
                if not first:
                    # The model is asking for the next chunk: the last one is done.
                    self._asked.release()
                first = False
                chunk = self._chunks.get()
                if chunk is None:
                    return
                yield chunk

        try:
            with torch.inference_mode():
                self._model.generate(
                    **{**first_inputs, "input_features": features(), "streamer": self._streamer}
                )
        except BaseException as error:  # reported to the caller of feed/flush
            self._error = error
            self._streamer.end()
        finally:
            self._asked.release(1_000_000)

    def _push(self, chunk) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._finish()
            raise RuntimeError("the ASR model stopped")
        self._chunks.put(chunk)
        self._asked.acquire()
        if self._error is not None:
            raise self._error

    def _drain(self, end: float) -> list[AsrTextEvent]:
        if self._streamer is None:
            return []
        end = max(end, self._events_end)
        events = []
        while True:
            try:
                text = self._streamer.text_queue.get_nowait()
            except queue.Empty:
                break
            if text and text.strip():
                events.append(AsrTextEvent(text=text, start=self._events_end, end=end))
        if events:
            self._events_end = end
        return events


class TransformersAsrBackend(AsrBackend):
    def __init__(self, device: str | None = None) -> None:
        # Where `load` puts the model: the GPU when there is one, unless the
        # caller (the residency manager's owner) wants it parked on the CPU.
        self._device = device or torch_device()
        self._model = None
        self._processor = None

    async def load(self, repo_id: str, revision: str) -> None:
        self._model, self._processor = await asyncio.to_thread(
            self._load, repo_id, revision, self._device
        )

    async def move(self, device: str) -> None:
        await asyncio.to_thread(move_model, self._model, device)

    @staticmethod
    def _load(repo_id: str, revision: str, device: str):
        processor = transformers.AutoProcessor.from_pretrained(repo_id, revision=revision)
        model = transformers.NemotronAsrStreamingForRNNT.from_pretrained(
            repo_id, revision=revision
        ).to(device)
        return model.eval(), processor

    def open_stream(self, config: StreamConfig) -> TransformersAsrStream:
        return TransformersAsrStream(
            self._model, self._processor, round_up_latency(config.latency_ms)
        )

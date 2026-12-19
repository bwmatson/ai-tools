"""The diarizer backend over `Nemotron3DiarizationForAudioFrameClassification`.

A stream cuts the audio the way the model card does: a first chunk, then one
chunk per `num_mel_frames_per_step`, each forward passing on the
`speaker_cache` of the one before, and a last chunk — flagged as last — for
what is left when the audio ends."""

import asyncio
import copy

import numpy as np
import torch
import transformers
from ai_tools_shared.models.asr import DiarizerMode

from ..audio.frames import SAMPLE_RATE
from .base import ActivityChunk, DiarizerBackend, DiarizerStream, StreamConfig
from .runtime import audio_window, drop_before, move_model, pcm16_to_float, torch_device

FRAME_MS = 10
_ACTIVE_PROBABILITY = 0.5


def _activity(logits: torch.Tensor) -> ActivityChunk:
    """Frames of a forward's logits (1, frames, speakers): the probability
    where a speaker is active, exactly 0 where not."""
    probabilities = logits[0].float().sigmoid()
    active = torch.where(probabilities > _ACTIVE_PROBABILITY, probabilities, 0.0)
    return ActivityChunk(frame_ms=FRAME_MS, rows=active.tolist())


class TransformersDiarizerStream(DiarizerStream):
    def __init__(self, model, processor, mode: DiarizerMode) -> None:
        self._model = model
        self._processor = copy.copy(processor)
        self._processor.set_streaming_mode(mode.value)
        self._mode = mode
        self._audio = np.zeros(0, dtype=np.float32)
        self._base = 0  # absolute sample index of `_audio[0]`
        self._started = False
        self._mel_frame_idx = 0
        self._speaker_cache = None

    @property
    def mode(self) -> DiarizerMode:
        return self._mode

    async def feed(self, pcm: bytes) -> list[ActivityChunk]:
        return await asyncio.to_thread(self._feed, pcm)

    async def flush(self) -> list[ActivityChunk]:
        return await asyncio.to_thread(self._flush)

    async def close(self) -> None:
        self._audio = np.zeros(0, dtype=np.float32)
        self._speaker_cache = None

    # -- everything below runs in a worker thread, one call at a time ------

    def _feed(self, pcm: bytes) -> list[ActivityChunk]:
        p = self._processor
        self._audio = np.concatenate([self._audio, pcm16_to_float(pcm)])
        chunks = []
        if not self._started and len(self._audio) >= p.num_samples_first_audio_chunk:
            chunks.append(self._forward(self._audio[: p.num_samples_first_audio_chunk], first=True))
            self._started = True
            self._mel_frame_idx = p.num_mel_frames_per_step
        while self._started:
            start = p.audio_chunk_start(self._mel_frame_idx)
            end = start + p.num_samples_per_audio_chunk
            if self._base + len(self._audio) < end:
                break
            chunks.append(
                self._forward(audio_window(self._audio, self._base, start, end), first=False)
            )
            self._mel_frame_idx += p.num_mel_frames_per_step
            keep_from = p.audio_chunk_start(self._mel_frame_idx)
            self._audio, self._base = drop_before(self._audio, self._base, keep_from)
        return chunks

    def _flush(self) -> list[ActivityChunk]:
        if self._started:
            start = self._processor.audio_chunk_start(self._mel_frame_idx)
            rest = audio_window(self._audio, self._base, start, self._base + len(self._audio))
        else:
            rest = self._audio
        if not len(rest):
            return []
        chunk = self._forward(rest, first=not self._started, last=True)
        self._audio = np.zeros(0, dtype=np.float32)
        return [chunk]

    def _forward(self, audio: np.ndarray, *, first: bool, last: bool = False) -> ActivityChunk:
        kwargs = {"is_last_audio_chunk": True} if last else {}
        inputs = self._processor(
            audio,
            sampling_rate=SAMPLE_RATE,
            is_streaming=True,
            is_first_audio_chunk=first,
            **kwargs,
        ).to(self._model.device, dtype=self._model.dtype)
        with torch.inference_mode():
            outputs = self._model(**inputs, speaker_cache=self._speaker_cache)
        self._speaker_cache = outputs.speaker_cache
        return _activity(outputs.logits)


class TransformersDiarizerBackend(DiarizerBackend):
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
        model = transformers.Nemotron3DiarizationForAudioFrameClassification.from_pretrained(
            repo_id, revision=revision
        ).to(device)
        return model.eval(), processor

    def open_stream(self, config: StreamConfig) -> TransformersDiarizerStream:
        return TransformersDiarizerStream(self._model, self._processor, config.diarizer_mode)

    async def diarize(self, pcm: bytes) -> list[ActivityChunk]:
        return await asyncio.to_thread(self._diarize, pcm)

    def _diarize(self, pcm: bytes) -> list[ActivityChunk]:
        inputs = self._processor(pcm16_to_float(pcm), sampling_rate=SAMPLE_RATE).to(
            self._model.device, dtype=self._model.dtype
        )
        with torch.inference_mode():
            logits = self._model(**inputs).logits
        segments = self._processor.extract_speaker_dict(logits, inputs.get("attention_mask"))[0]
        rows = [[0.0] * logits.shape[2] for _ in range(logits.shape[1])]
        for segment in segments:
            first = round(segment["Start"] * 1000 / FRAME_MS)
            last = min(round(segment["End"] * 1000 / FRAME_MS), len(rows))
            for frame in range(first, last):
                rows[frame][segment["Speaker"]] = 1.0
        return [ActivityChunk(frame_ms=FRAME_MS, rows=rows)]

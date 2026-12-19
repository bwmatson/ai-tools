"""`POST /v1/audio/transcriptions`: a recording through the same pipeline as a
live session, at the ASR's highest latency, with the diarizer run offline."""

import asyncio
import itertools
import logging
import shutil
import tempfile
from contextlib import aclosing
from pathlib import Path

from ai_tools_shared.models.asr import (
    DiarizerMode,
    FinalEvent,
    RelabelEvent,
    ResponseFormat,
    TranscriptionResponse,
    TranscriptSegment,
    VerboseTranscriptionResponse,
)
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse
from opentelemetry import trace

from ..audio.decode import DecodeError, decode_pcm
from ..audio.frames import drain_chunks, pcm_bytes
from ..auth import require_api_key
from ..backends.base import SUPPORTED_LATENCIES_MS, AsrBackend, DiarizerBackend, StreamConfig
from ..merge.merger import Merger, join_text
from ..settings import Settings

logger = logging.getLogger(__name__)

router = APIRouter()


async def _duration_s(path: Path, settings: Settings) -> float:
    """The audio's length, from decoding it through: 400 when it cannot be
    decoded, 413 as soon as it is longer than the maximum."""
    total = 0
    try:
        async with aclosing(decode_pcm(path, chunk_bytes=1 << 20)) as pcm:
            async for chunk in pcm:
                total += len(chunk)
                if total / pcm_bytes(1000) > settings.asr_max_file_s:
                    raise HTTPException(
                        413, f"the audio is longer than the {settings.asr_max_file_s:g} s maximum"
                    )
    except DecodeError:
        raise HTTPException(400, "the audio could not be decoded") from None
    if total == 0:
        raise HTTPException(400, "the audio could not be decoded")
    return total / pcm_bytes(1000)


async def _transcribe(
    path: Path, settings: Settings, asr: AsrBackend, diarizer: DiarizerBackend
) -> list[TranscriptSegment]:
    latency_ms = SUPPORTED_LATENCIES_MS[-1]
    stream = asr.open_stream(
        StreamConfig(latency_ms=latency_ms, diarizer_mode=DiarizerMode.offline)
    )
    merger = Merger(settings.asr_max_speakers)
    events: list[FinalEvent | RelabelEvent] = []
    pcm: list[bytes] = []
    ids = itertools.count()

    def take(items) -> None:
        for e in items:
            events.extend(merger.submit(next(ids), e.text, e.start, e.end))

    try:
        async with aclosing(
            decode_pcm(path, chunk_bytes=pcm_bytes(settings.asr_file_chunk_ms))
        ) as chunks:
            async for chunk in chunks:
                pcm.append(chunk)
                take(await stream.feed(chunk))
        # Silence at least as long as the model's delay, so it emits the last words.
        silence = pcm_bytes(settings.asr_file_chunk_ms)
        for _ in range(drain_chunks(stream.delay_ms, settings.asr_file_chunk_ms)):
            take(await stream.feed(bytes(silence)))
        take(await stream.flush())
    finally:
        await stream.close()
    audio = b"".join(pcm)
    pcm.clear()  # the diarizer takes the whole file; do not hold a second copy
    for activity in await diarizer.diarize(audio):
        events.extend(merger.add_activity(activity))
    events.extend(merger.flush())
    return _segments(events)


def _segments(events: list[FinalEvent | RelabelEvent]) -> list[TranscriptSegment]:
    """The finals with later relabels applied, neighbours of one speaker joined."""
    finals = {e.id: e for e in events if isinstance(e, FinalEvent)}
    speakers = {i: f.speaker for i, f in finals.items()}
    for e in events:
        if isinstance(e, RelabelEvent):
            speakers[e.event_id] = e.speaker
    segments: list[TranscriptSegment] = []
    for i, final in sorted(finals.items()):
        if segments and segments[-1].speaker == speakers[i]:
            last = segments[-1]
            segments[-1] = TranscriptSegment(
                start=last.start,
                end=final.end,
                text=join_text([last.text, final.text]),
                speaker=last.speaker,
            )
        else:
            segments.append(
                TranscriptSegment(
                    start=final.start, end=final.end, text=final.text, speaker=speakers[i]
                )
            )
    return segments


@router.post("/v1/audio/transcriptions", dependencies=[Depends(require_api_key)])
async def transcribe(
    request: Request,
    file: UploadFile = File(),  # noqa: B008
    model: str = Form(),
    response_format: str = Form(ResponseFormat.json),
):
    state = request.app.state
    try:
        fmt = ResponseFormat(response_format)
    except ValueError:
        raise HTTPException(400, f"unsupported response_format {response_format!r}") from None
    if state.asr_backend is None or state.diarizer_backend is None:
        raise HTTPException(503, "the models are not loaded")
    if not state.slots.acquire():
        raise HTTPException(429, "no free transcription slot")
    try:
        with (
            trace.get_tracer(__name__).start_as_current_span("asr.file_job") as span,
            tempfile.TemporaryDirectory() as tmp,
        ):
            path = Path(tmp) / "upload"
            with path.open("wb") as out:
                await asyncio.to_thread(shutil.copyfileobj, file.file, out)
            duration = await _duration_s(path, state.settings)
            async with state.residency.lease():
                segments = await _transcribe(
                    path, state.settings, state.asr_backend, state.diarizer_backend
                )
            span.set_attribute("audio.duration_s", duration)
            span.set_attribute("transcript.segments", len(segments))
            logger.info("file transcribed: %.1f s of audio, %d segments", duration, len(segments))
    finally:
        state.slots.release()
    text = join_text(s.text for s in segments)
    if fmt == ResponseFormat.text:
        return PlainTextResponse(text)
    if fmt == ResponseFormat.json:
        return TranscriptionResponse(text=text)
    return VerboseTranscriptionResponse(text=text, duration=duration, segments=segments)

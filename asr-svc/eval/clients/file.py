"""The file client: one clip through `POST /v1/audio/transcriptions` as `verbose_json`."""

import io
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections.abc import Callable

from ai_tools_shared.models.asr import ResponseFormat, VerboseTranscriptionResponse
from pydantic import BaseModel, ConfigDict, ValidationError

from .stream import SAMPLE_RATE, Failure

# The service ignores which model is named; the route requires the field.
MODEL_FIELD = "asr-svc"
TIMEOUT_S = 3600.0


class FileResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    response: VerboseTranscriptionResponse | None
    elapsed_s: float
    failure: Failure | None = None


def _wav(pcm: bytes) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(pcm)
    return buffer.getvalue()


def _multipart(boundary: str, wav: bytes) -> bytes:
    fields = {"model": MODEL_FIELD, "response_format": ResponseFormat.verbose_json.value}
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    parts.append(
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="clip.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n".encode()
        + wav
        + f"\r\n--{boundary}--\r\n".encode()
    )
    return b"".join(parts)


def transcribe_file(
    url: str,
    api_key: str,
    pcm: bytes,
    *,
    clock: Callable[[], float] | None = None,
) -> FileResult:
    """Post the PCM16 16 kHz mono clip as a WAV upload with the key in `X-Api-Key`.

    A refusal (400, 401, 413, 429, ...) is a `failure` carrying the status, not an exception.
    """
    clock = clock or time.monotonic
    boundary = uuid.uuid4().hex
    request = urllib.request.Request(
        url.rstrip("/") + "/v1/audio/transcriptions",
        data=_multipart(boundary, _wav(pcm)),
        headers={
            "X-Api-Key": api_key,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    started = clock()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:
            body = reply.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:200]
        failure = Failure(code=error.code, message=f"HTTP {error.code}: {detail}")
        return FileResult(response=None, elapsed_s=clock() - started, failure=failure)
    except OSError as error:
        failure = Failure(code=None, message=f"{type(error).__name__}: {error}")
        return FileResult(response=None, elapsed_s=clock() - started, failure=failure)
    elapsed = clock() - started
    try:
        response = VerboseTranscriptionResponse.model_validate_json(body)
    except ValidationError:
        failure = Failure(code=200, message="the reply is not a verbose_json transcription")
        return FileResult(response=None, elapsed_s=elapsed, failure=failure)
    return FileResult(response=response, elapsed_s=elapsed)

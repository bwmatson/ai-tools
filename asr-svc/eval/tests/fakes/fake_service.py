"""A loopback stand-in for the ASR service: `/health`, `/v1/models`, `WS /v1/stream` and
`POST /v1/audio/transcriptions`, built from `ai_tools_shared.models.asr` (never from `asr-svc/src`).

The stream replays a script: `started` after `start`, each scripted event once its frame count
is reached (or on `end`), then `done` and a close with `close_code`. It records what the client
sent, in order, so a test can tell what the tool did.
"""

import socket
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Thread

import uvicorn
from ai_tools_shared.models.asr import (
    ClientMessage,
    DiarizerMode,
    DoneEvent,
    EndMessage,
    ModelList,
    ServerEvent,
    StartedEvent,
    StartMessage,
    TranscriptSegment,
    VerboseTranscriptionResponse,
)
from fakes.probe_service import MODELS, SERVICE_KEY
from fastapi import FastAPI, File, Form, Header, UploadFile, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, TypeAdapter

PCM_BYTES_PER_SECOND = 32000
WAV_HEADER_BYTES = 44

_client_message = TypeAdapter(ClientMessage)


class ScriptedEvent(BaseModel):
    """`after_frames` binary frames received; none means on `end`, before `done`."""

    model_config = ConfigDict(frozen=True)

    event: ServerEvent
    after_frames: int | None = None


class FileRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    api_key: str | None
    model: str
    response_format: str
    upload_bytes: int
    upload_starts_with: bytes


class FakeService:
    """Knobs: `script`, `close_code` (sent after `done`), `close_after_frames` (close there,
    without waiting for `end`), `close_on_connect` (accept, then close with that code),
    `hold_done` (after `end`, send nothing and never close), `done_speakers`, `file_status`
    (answer the file route with it), `file_response`."""

    def __init__(
        self,
        *,
        accepted_key: str = SERVICE_KEY,
        script: list[ScriptedEvent] | None = None,
        close_code: int = 1000,
        close_after_frames: int | None = None,
        close_on_connect: int | None = None,
        hold_done: bool = False,
        done_speakers: int = 2,
        file_status: int | None = None,
        file_response: VerboseTranscriptionResponse | None = None,
    ) -> None:
        self.accepted_key = accepted_key
        self.script = script or []
        self.close_code = close_code
        self.close_after_frames = close_after_frames
        self.close_on_connect = close_on_connect
        self.hold_done = hold_done
        self.done_speakers = done_speakers
        self.file_status = file_status
        self.file_response = file_response
        self.url = ""
        # What the client sent on the stream, in order: "start", "frame" and "end".
        self.received: list[str] = []
        self.starts: list[StartMessage] = []
        self.frame_sizes: list[int] = []
        self.stream_keys: list[str | None] = []
        self.file_requests: list[FileRequest] = []


def _build_app(service: FakeService) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    async def health() -> dict[str, bool]:
        return {"ready": True}

    @app.get("/v1/models")
    async def models(x_api_key: str | None = Header(default=None)):
        if x_api_key != service.accepted_key:
            return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)
        return ModelList.model_validate({"object": "list", "data": MODELS})

    @app.websocket("/v1/stream")
    async def stream(ws: WebSocket) -> None:
        key = ws.headers.get("x-api-key")
        service.stream_keys.append(key)
        if key != service.accepted_key:
            await ws.close()  # before accepting: the handshake is refused with a 403
            return
        await ws.accept()
        if service.close_on_connect is not None:
            await ws.close(code=service.close_on_connect)
            return
        frames = 0
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                return
            if message.get("bytes") is not None:
                frames += 1
                service.received.append("frame")
                service.frame_sizes.append(len(message["bytes"]))
                for step in service.script:
                    if step.after_frames == frames:
                        await ws.send_text(step.event.model_dump_json())
                if service.close_after_frames == frames:
                    await ws.close(code=service.close_code)
                    return
                continue
            parsed = _client_message.validate_json(message["text"])
            if isinstance(parsed, StartMessage):
                service.received.append("start")
                service.starts.append(parsed)
                started = StartedEvent(
                    latency_ms=parsed.latency_ms, diarizer_mode=DiarizerMode.low_latency
                )
                await ws.send_text(started.model_dump_json())
            elif isinstance(parsed, EndMessage):
                service.received.append("end")
                for step in service.script:
                    if step.after_frames is None:
                        await ws.send_text(step.event.model_dump_json())
                if service.hold_done:
                    continue
                done = DoneEvent(
                    duration_s=sum(service.frame_sizes) / PCM_BYTES_PER_SECOND,
                    speakers=service.done_speakers,
                )
                await ws.send_text(done.model_dump_json())
                await ws.close(code=service.close_code)
                return

    @app.post("/v1/audio/transcriptions")
    async def transcribe(
        file: UploadFile = File(),  # noqa: B008
        model: str = Form(),
        response_format: str = Form("json"),
        x_api_key: str | None = Header(default=None),
    ):
        upload = await file.read()
        service.file_requests.append(
            FileRequest(
                api_key=x_api_key,
                model=model,
                response_format=response_format,
                upload_bytes=len(upload),
                upload_starts_with=upload[:4],
            )
        )
        if x_api_key != service.accepted_key:
            return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)
        if service.file_status is not None:
            return JSONResponse({"detail": "refused"}, status_code=service.file_status)
        if service.file_response is not None:
            return service.file_response
        duration = max(len(upload) - WAV_HEADER_BYTES, 0) / PCM_BYTES_PER_SECOND
        segment = TranscriptSegment(
            start=0.0, end=duration, text="hello world", speaker="speaker_0"
        )
        return VerboseTranscriptionResponse(
            text="hello world", duration=duration, segments=[segment]
        )

    return app


@contextmanager
def serve(service: FakeService) -> Iterator[FakeService]:
    """Serve on a free loopback port until the block ends; the server thread is joined."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    service.url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(_build_app(service), log_level="warning"))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]})
    thread.start()
    try:
        yield service
    finally:
        server.should_exit = True
        thread.join()
        sock.close()

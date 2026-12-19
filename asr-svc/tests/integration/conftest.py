"""Fixtures the `e2e` tests share: the real models loaded once for the
whole run, from the pinned revisions in the environment, and the two committed
speech clips decoded to the PCM the service takes.

These run on the host against its GPU, so they need ASR_MODEL_REVISION and
ASR_DIARIZER_REVISION in the environment (`scripts/dev-stack.sh test` exports
them from the env file). Never the checkout's `.env`.

The host process loads its own copy of both models onto the GPU, next to the
copy the dev stack's asr-svc container already holds: on a GPU too small for
two copies a CUDA OOM here is that, not a code fault (stop the dev asr-svc for
the run). The first run also pulls the weights, several GB, into the host's
`~/.cache/huggingface`, not the container's cache volume."""

import asyncio
import re
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
import yaml
from pydantic import ValidationError
from pydantic_settings import BaseSettings
from src.audio.decode import decode_pcm
from src.audio.frames import pcm_bytes
from src.backends.loading import load_models
from src.backends.transformers_asr import TransformersAsrBackend
from src.backends.transformers_diarizer import TransformersDiarizerBackend
from src.main import create_app
from src.serve import Server, build_config
from src.settings import Settings

_AUDIO = Path(__file__).resolve().parents[1] / "fixtures" / "audio"
_COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"
_UNITS = {"K": 1024, "M": 1024**2, "G": 1024**3}


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    try:
        return Settings(_env_file=None)
    except ValidationError as error:
        pytest.fail(f"ASR_MODEL_REVISION and ASR_DIARIZER_REVISION must be set: {error}")


@pytest.fixture(scope="session")
def live_backends(live_settings) -> tuple[TransformersAsrBackend, TransformersDiarizerBackend]:
    """Both real backends, loaded through the start-up path onto the GPU."""
    asr, diarizer = TransformersAsrBackend(), TransformersDiarizerBackend()
    asyncio.run(load_models(live_settings, asr, diarizer))
    return asr, diarizer


async def _decode(path: Path) -> bytes:
    return b"".join([chunk async for chunk in decode_pcm(path, chunk_bytes=pcm_bytes(1000))])


@pytest.fixture(scope="session")
def single_speaker_pcm() -> bytes:
    return asyncio.run(_decode(_AUDIO / "single_speaker.flac"))


@pytest.fixture(scope="session")
def two_speakers_pcm() -> bytes:
    return asyncio.run(_decode(_AUDIO / "two_speakers.flac"))


@pytest.fixture(scope="session")
def container_memory_limit() -> int:
    """asr-svc's `mem_limit` in the compose file, in bytes."""
    limit = yaml.safe_load(_COMPOSE.read_text())["services"]["asr-svc"]["mem_limit"]
    number, unit = re.fullmatch(r"(\d+)([KMG])", str(limit)).groups()
    return int(number) * _UNITS[unit]


class LiveStackSettings(BaseSettings):
    """Which service to aim at, from the host. `scripts/dev-stack.sh test` sets
    ASR_URL to the dev stack's and ASR_API_KEY to the service's own key, the
    one consumers are given. LITELLM_MASTER_KEY is only read to check that no
    test is handed it."""

    asr_url: str = "http://localhost:7700"
    asr_api_key: str = ""
    litellm_master_key: str = ""


@pytest.fixture(scope="session")
def stack() -> LiveStackSettings:
    settings = LiveStackSettings()
    if not settings.asr_api_key:
        pytest.fail("ASR_API_KEY must be set: run through scripts/dev-stack.sh test")
    return settings


@pytest_asyncio.fixture
async def short_idle_service(live_backends, live_settings, api_key) -> AsyncIterator[str]:
    """This process's own asr-svc, on a free port with the real models: one
    live slot and a two-second transport-idle timeout, for the tests that need
    a quiet client to be cut off without waiting out the stack's 15 seconds.
    Yields its base URL; the key is `api_key`."""
    asr, diarizer = live_backends

    async def no_load() -> None:
        return None

    settings = live_settings.model_copy(
        update={"asr_idle_timeout_s": 2, "asr_max_live_sessions": 1}
    )
    app = create_app(settings, load_models=no_load, asr_backend=asr, diarizer_backend=diarizer)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    up = asyncio.Event()

    class StartupSignalling(Server):
        async def startup(self, sockets=None) -> None:
            await super().startup(sockets)
            up.set()

    server = StartupSignalling(build_config(app, settings, log_level="warning"), app)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    waiter = asyncio.create_task(up.wait())
    await asyncio.wait({waiter, task}, return_when=asyncio.FIRST_COMPLETED)
    waiter.cancel()
    if task.done():
        sock.close()
        task.result()  # a server that failed to start says why
        pytest.fail("the server stopped before it started")
    try:
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        await task
        sock.close()

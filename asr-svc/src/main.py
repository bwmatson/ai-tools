"""App factory. The lifespan runs the load step in the background and sets
`app.state.ready` when it returns (a failure is logged and
`app.state.load_task_done` is set either way), so `/health` can say "not ready" while the
models load."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from shared.logging_config import configure_logging
from shared.otel import init_tracer_provider

from .backends.base import AsrBackend, DiarizerBackend
from .backends.residency import GpuResidency
from .routes.health import router as health_router
from .routes.stream import router as stream_router
from .routes.transcriptions import router as transcriptions_router
from .session.clock import Clock, RealClock
from .session.slots import Slots
from .settings import Settings

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings,
    *,
    load_models: Callable[[], Awaitable[None]],
    asr_backend: AsrBackend | None = None,
    diarizer_backend: DiarizerBackend | None = None,
    clock: Clock | None = None,
    gpu_device: str = "cpu",
) -> FastAPI:
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async def load() -> None:
            # A failed load must be seen: left in an unawaited task it would
            # only look like a slow one, /health not ready forever.
            try:
                await load_models()
            except Exception:
                logger.exception("model load failed; the service stays not ready")
            else:
                app.state.ready.set()
            finally:
                app.state.load_task_done.set()

        init_tracer_provider("asr-svc")
        task = asyncio.create_task(load())
        try:
            yield
        finally:
            task.cancel()
            await app.state.residency.aclose()

    app = FastAPI(lifespan=lifespan)
    app.state.settings = settings
    app.state.asr_backend = asr_backend
    app.state.diarizer_backend = diarizer_backend
    app.state.clock = clock or RealClock()
    app.state.residency = GpuResidency(
        app.state.clock,
        [b for b in (asr_backend, diarizer_backend) if b is not None],
        device=gpu_device,
        idle_s=settings.asr_gpu_idle_unload_s,
    )
    app.state.slots = Slots(settings.asr_max_live_sessions)
    app.state.sessions = set()
    app.state.ready = asyncio.Event()
    app.state.load_task_done = asyncio.Event()
    app.include_router(health_router)
    app.include_router(stream_router)
    app.include_router(transcriptions_router)
    return app


def main() -> None:
    """The container's entry point: the real backends, served on `settings.port`."""
    from .backends.loading import load_models
    from .backends.runtime import torch_device
    from .backends.transformers_asr import TransformersAsrBackend
    from .backends.transformers_diarizer import TransformersDiarizerBackend
    from .serve import serve

    settings = Settings()  # pyrefly: ignore[missing-argument]
    device = torch_device()
    # With unloading on, the models start in host memory and a lease brings them over.
    parked = "cpu" if settings.asr_gpu_idle_unload_s > 0 else device
    asr = TransformersAsrBackend(parked)
    diarizer = TransformersDiarizerBackend(parked)
    app = create_app(
        settings,
        load_models=lambda: load_models(settings, asr, diarizer),
        asr_backend=asr,
        diarizer_backend=diarizer,
        gpu_device=device,
    )
    asyncio.run(serve(app, settings, host="0.0.0.0", port=settings.port).serve())

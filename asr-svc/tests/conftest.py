import pytest
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.fake_clock import FakeClock
from fastapi import FastAPI
from shared.auth.settings import settings as auth_settings
from src.main import create_app
from src.settings import Settings

API_KEY = "test-key"


@pytest.fixture(autouse=True)
def _keep_test_log_handlers(monkeypatch):
    """`configure_logging` replaces the root logger's handlers, caplog's
    included; the app factory calls it, so tests leave it out."""
    monkeypatch.setattr("src.main.configure_logging", lambda: None)


@pytest.fixture
def asr_revision() -> str:
    return "a" * 40


@pytest.fixture
def diarizer_revision() -> str:
    return "b" * 40


@pytest.fixture
def settings(monkeypatch, tmp_path, asr_revision, diarizer_revision) -> Settings:
    """Settings as the container would load them: the two model revisions
    pinned in the environment, nothing else set. Runs from an empty directory
    so no developer `.env` leaks in."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASR_MODEL_REVISION", asr_revision)
    monkeypatch.setenv("ASR_DIARIZER_REVISION", diarizer_revision)
    return Settings(_env_file=None)


@pytest.fixture
def api_key(monkeypatch) -> str:
    """The key this container's own `shared.auth` gate checks against."""
    monkeypatch.setattr(auth_settings, "api_key", API_KEY)
    return API_KEY


@pytest.fixture
def auth_headers(api_key) -> dict[str, str]:
    return {"X-Api-Key": api_key}


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


async def _no_load() -> None:
    return None


@pytest.fixture
def build_app(settings, api_key, clock):
    """`build_app(asr, diarizer, **setting_overrides)`: the real app with the
    fake backends and the fake clock injected through the app factory."""

    def build(asr: FakeAsrBackend, diarizer: FakeDiarizerBackend, **overrides) -> FastAPI:
        return create_app(
            settings.model_copy(update=overrides),
            load_models=_no_load,
            asr_backend=asr,
            diarizer_backend=diarizer,
            clock=clock,
        )

    return build

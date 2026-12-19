"""Model loading at start-up (asr-streaming-service task 6.3): offline from
the cache, once, and `/health` ready only after both loads.

An unpinned revision never reaches the loader: `Settings` refuses it
(tests/test_settings.py), which is the service refusing to start."""

import asyncio
import os
from functools import partial

import huggingface_hub
import pytest
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fastapi.testclient import TestClient
from huggingface_hub.errors import LocalEntryNotFoundError
from src.backends.loading import load_models
from src.main import create_app


class FakeHub:
    """`snapshot_download` as the hub client: a cache lookup
    (`local_files_only=True`) succeeds for what is cached, and any other call
    is a network call, which fails unless the hub is online."""

    def __init__(self, cached: set[tuple[str, str]], *, online: bool) -> None:
        self.cached = set(cached)
        self.online = online
        self.network_calls: list[tuple[str, str]] = []

    def __call__(
        self, repo_id: str, *, revision: str, local_files_only: bool = False, **_kw
    ) -> str:
        if local_files_only:
            if (repo_id, revision) not in self.cached:
                raise LocalEntryNotFoundError(f"{repo_id} is not cached")
            return f"/cache/{repo_id}"
        self.network_calls.append((repo_id, revision))
        if not self.online:
            raise ConnectionError("the hub is unreachable")
        self.cached.add((repo_id, revision))
        return f"/cache/{repo_id}"


@pytest.fixture
def models(settings) -> set[tuple[str, str]]:
    return {
        (settings.asr_model_id, settings.asr_model_revision),
        (settings.asr_diarizer_model_id, settings.asr_diarizer_revision),
    }


@pytest.fixture(autouse=True)
def hub_env(monkeypatch):
    # `load_models` also sets the hub library's own constant; restore both.
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setattr(huggingface_hub.constants, "HF_HUB_OFFLINE", False)


@pytest.mark.asyncio
async def test_both_models_load_from_the_cache_with_no_network_call(settings, models):
    hub = FakeHub(models, online=False)
    asr, diarizer = FakeAsrBackend([]), FakeDiarizerBackend([])

    await load_models(settings, asr, diarizer, snapshot_download=hub)

    assert hub.network_calls == []
    assert asr.loaded == [(settings.asr_model_id, settings.asr_model_revision)]
    assert diarizer.loaded == [(settings.asr_diarizer_model_id, settings.asr_diarizer_revision)]
    assert os.environ["HF_HUB_OFFLINE"] == "1"


@pytest.mark.asyncio
async def test_the_first_pull_fetches_each_pinned_revision_once_then_goes_offline(settings, models):
    hub = FakeHub(set(), online=True)
    asr, diarizer = FakeAsrBackend([]), FakeDiarizerBackend([])

    await load_models(settings, asr, diarizer, snapshot_download=hub)

    assert sorted(hub.network_calls) == sorted(models)
    assert len(asr.loaded) == len(diarizer.loaded) == 1
    assert os.environ["HF_HUB_OFFLINE"] == "1"


def _client(settings, models, asr, diarizer) -> tuple[TestClient, object]:
    load = partial(
        load_models, settings, asr, diarizer, snapshot_download=FakeHub(models, online=False)
    )
    app = create_app(settings, load_models=load, asr_backend=asr, diarizer_backend=diarizer)
    return TestClient(app), app


class _GatedAsr(FakeAsrBackend):
    def __init__(self) -> None:
        super().__init__([])
        self.gate = asyncio.Event()
        self.done = asyncio.Event()

    async def load(self, repo_id: str, revision: str) -> None:
        await self.gate.wait()
        await super().load(repo_id, revision)
        self.done.set()


class _GatedDiarizer(FakeDiarizerBackend):
    def __init__(self) -> None:
        super().__init__([])
        self.gate = asyncio.Event()

    async def load(self, repo_id: str, revision: str) -> None:
        await self.gate.wait()
        await super().load(repo_id, revision)


async def _first_of(*events: asyncio.Event) -> None:
    waits = [asyncio.ensure_future(event.wait()) for event in events]
    await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
    for wait in waits:
        wait.cancel()


def test_health_turns_ready_only_after_both_models_are_loaded(settings, models):
    asr, diarizer = _GatedAsr(), _GatedDiarizer()
    client, app = _client(settings, models, asr, diarizer)
    with client:
        assert client.get("/health").status_code == 503

        client.portal.call(asr.gate.set)
        # The load task finishing early means a failed load: the assertions
        # below then fail, without waiting for an event that cannot come.
        client.portal.call(_first_of, asr.done, app.state.load_task_done)
        assert asr.done.is_set()
        assert client.get("/health").status_code == 503

        client.portal.call(diarizer.gate.set)
        client.portal.call(_first_of, app.state.ready, app.state.load_task_done)
        assert client.get("/health").status_code == 200


def test_each_backend_is_loaded_once_per_start(settings, models):
    asr, diarizer = FakeAsrBackend([]), FakeDiarizerBackend([])
    client, app = _client(settings, models, asr, diarizer)
    with client:
        client.portal.call(_first_of, app.state.ready, app.state.load_task_done)
        assert client.get("/health").status_code == 200
        client.get("/health")

    assert len(asr.loaded) == 1
    assert len(diarizer.loaded) == 1

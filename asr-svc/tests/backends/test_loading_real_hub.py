"""The offline load against the real huggingface-hub 2.x (huggingface-hub-moves-to-2
change, task 1.2): a cache in the hub's own layout, `HF_HUB_OFFLINE=1`, and no fake
in place of the library. The only boundary is the network, so a socket that records
any connection attempt stands in for it."""

import socket
from importlib.metadata import version
from pathlib import Path

import huggingface_hub
import pytest
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from huggingface_hub.errors import LocalEntryNotFoundError
from src.backends.loading import load_models


def _cache_repo(cache: Path, repo_id: str, commit: str) -> None:
    """A tiny repository at `commit`, as the hub lays it out:
    `models--<org>--<name>/{blobs,refs,snapshots/<commit>}`."""
    folder = cache / ("models--" + repo_id.replace("/", "--"))
    (folder / "blobs").mkdir(parents=True)
    (folder / "refs").mkdir()
    (folder / "snapshots" / commit).mkdir(parents=True)
    (folder / "refs" / "main").write_text(commit)
    blob = folder / "blobs" / ("c" * 40)
    blob.write_text('{"model_type": "tiny"}')
    (folder / "snapshots" / commit / "config.json").symlink_to(Path("../../blobs") / blob.name)


@pytest.fixture
def cache(tmp_path, settings, asr_revision, diarizer_revision, monkeypatch) -> Path:
    cache = tmp_path / "hub-cache"
    _cache_repo(cache, settings.asr_model_id, asr_revision)
    _cache_repo(cache, settings.asr_diarizer_model_id, diarizer_revision)
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    monkeypatch.setattr(huggingface_hub.constants, "HF_HUB_CACHE", str(cache))
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setattr(huggingface_hub.constants, "HF_HUB_OFFLINE", True)
    return cache


@pytest.fixture
def connection_attempts(monkeypatch) -> list:
    attempts: list = []

    def refuse(self, address):
        attempts.append(address)
        raise ConnectionRefusedError(address)

    monkeypatch.setattr(socket.socket, "connect", refuse)
    return attempts


def _assert_hub_is_2x() -> None:
    assert version("huggingface-hub").split(".")[0] == "2"


@pytest.mark.asyncio
async def test_a_pinned_repository_loads_from_the_cache_with_no_network_call(
    settings, cache, connection_attempts, asr_revision, diarizer_revision
):
    _assert_hub_is_2x()
    asr, diarizer = FakeAsrBackend([]), FakeDiarizerBackend([])

    await load_models(settings, asr, diarizer)

    assert asr.loaded == [(settings.asr_model_id, asr_revision)]
    assert diarizer.loaded == [(settings.asr_diarizer_model_id, diarizer_revision)]
    snapshot = huggingface_hub.snapshot_download(settings.asr_model_id, revision=asr_revision)
    assert (Path(snapshot) / "config.json").read_text() == '{"model_type": "tiny"}'
    assert connection_attempts == []


@pytest.mark.asyncio
async def test_a_revision_that_is_not_cached_fails_offline_with_no_connection_attempt(
    settings, cache, connection_attempts
):
    _assert_hub_is_2x()
    missing = settings.model_copy(update={"asr_model_revision": "d" * 40})
    asr, diarizer = FakeAsrBackend([]), FakeDiarizerBackend([])

    with pytest.raises(LocalEntryNotFoundError):
        await load_models(missing, asr, diarizer)

    assert asr.loaded == [] and diarizer.loaded == []
    assert connection_attempts == []

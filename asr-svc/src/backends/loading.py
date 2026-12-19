"""Model loading at start-up: both backends, once, from the pinned revisions,
with the hub offline after the first pull."""

import asyncio
from collections.abc import Callable
from os import environ as process_env

import huggingface_hub
from huggingface_hub import constants
from huggingface_hub.errors import LocalEntryNotFoundError

from ..settings import Settings
from .base import AsrBackend, DiarizerBackend


def _ensure_cached(snapshot_download: Callable[..., str], repo_id: str, revision: str) -> None:
    """The pinned revision in the local cache, pulled from the hub only when it is not there."""
    try:
        snapshot_download(repo_id, revision=revision, local_files_only=True)
    except LocalEntryNotFoundError:
        snapshot_download(repo_id, revision=revision)


async def load_models(
    settings: Settings,
    asr: AsrBackend,
    diarizer: DiarizerBackend,
    *,
    snapshot_download: Callable[..., str] = huggingface_hub.snapshot_download,
) -> None:
    models = [
        (asr, settings.asr_model_id, settings.asr_model_revision),
        (diarizer, settings.asr_diarizer_model_id, settings.asr_diarizer_revision),
    ]
    for _backend, repo_id, revision in models:
        await asyncio.to_thread(_ensure_cached, snapshot_download, repo_id, revision)
    # (This writes the environment for the hub library; settings stay the only reader.)
    # Everything is cached: from here the hub is not asked for anything. The
    # library reads the variable when it is imported, so its constant is set too.
    process_env["HF_HUB_OFFLINE"] = "1"
    constants.HF_HUB_OFFLINE = True
    for backend, repo_id, revision in models:
        await backend.load(repo_id, revision)

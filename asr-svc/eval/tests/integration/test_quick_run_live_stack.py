"""`python -m eval run --profile quick` as a client of the dev stack's asr-svc, over open datasets.

Run by `poe eval-test -m e2e`, not by `scripts/dev-stack.sh test` (which never collects
`eval`): the caller exports `ASR_URL` (the dev stack's `http://127.0.0.1:7434`) and `ASR_API_KEY`
(the dev stack's asr-svc key, from the live `.env`) first. `ASR_URL` defaults to the live stack's
`http://localhost:7700`, like the service's own live-stack tests. It needs the service up with its
real models, the hub reachable and about 24 minutes. The numbers are recorded in the report, not
asserted."""

import json
import os
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

import pytest
from ai_tools_shared.models.asr import ModelInfo
from eval.cli import DEFAULT_CONFIG, EXIT_DATASET, EXIT_OK, EXIT_SERVICE
from eval.config import load_config
from eval.report.model import ReportModel
from fakes.dataset_config import write_config
from pydantic_settings import BaseSettings

pytestmark = pytest.mark.e2e

ASR_DIR = Path(__file__).resolve().parents[3]
RUN_TIMEOUT_S = 3600
OPEN_SETS = ("openslr/librispeech_asr", "diarizers-community/ami")
GATED_SET = "talkbank/callhome"


class LiveStackSettings(BaseSettings):
    """Which service to aim at: `ASR_URL` and `ASR_API_KEY`, as asr-svc's own live tests do."""

    asr_url: str = "http://localhost:7700"
    asr_api_key: str = ""


@pytest.fixture(scope="module")
def service_url() -> str:
    return LiveStackSettings().asr_url


@pytest.fixture(scope="module")
def service_key() -> str:
    key = LiveStackSettings().asr_api_key
    if not key:
        pytest.fail("ASR_API_KEY must be set to a key the aimed-at asr-svc accepts")
    return key


def _config_with(tmp_path: Path, hub_ids: tuple[str, ...]) -> Path:
    """The committed config cut down to the named sets: same pins, profiles and seed."""
    committed = tomllib.loads(DEFAULT_CONFIG.read_text())
    kept = [d for d in committed["datasets"] if d["id"] in hub_ids]
    assert len(kept) == len(hub_ids)
    return write_config(
        tmp_path / "config.toml",
        kept,
        committed["profiles"],
        committed["duration_buckets_s"],
        seed=committed["seed"],
    )


def _models(url: str, key: str) -> list[ModelInfo]:
    request = urllib.request.Request(url.rstrip("/") + "/v1/models", headers={"X-Api-Key": key})
    with urllib.request.urlopen(request, timeout=30) as response:
        return [ModelInfo.model_validate(m) for m in json.loads(response.read())["data"]]


def _eval(
    tmp_path: Path, config: Path, url: str, key: str, *, hf_token: bool
) -> subprocess.CompletedProcess[str]:
    """The command as a person runs it, in its own process. Without a token it also gets an
    empty hub cache folder, so what it fetched can be told."""
    tokens = ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")
    env = {k: v for k, v in os.environ.items() if hf_token or k not in tokens}
    env.update(
        ASR_EVAL_URL=url,
        ASR_EVAL_API_KEY=key,
        ASR_EVAL_RESULTS_DIR=str(tmp_path / "results"),
    )
    if not hf_token:
        env["HF_HOME"] = str(tmp_path / "hf-home")
    return subprocess.run(
        [sys.executable, "-m", "eval", "run", "--profile", "quick", "--config", str(config)],
        cwd=ASR_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=RUN_TIMEOUT_S,
    )


def test_a_quick_run_writes_both_files_and_leaves_the_models_unchanged(
    tmp_path, service_url, service_key
):
    config = _config_with(tmp_path, OPEN_SETS)
    models_before = _models(service_url, service_key)

    result = _eval(tmp_path, config, service_url, service_key, hf_token=True)

    assert result.returncode == EXIT_OK, result.stderr
    (run_dir,) = (tmp_path / "results").iterdir()
    assert (run_dir / "summary.md").read_text().strip()
    report = ReportModel.model_validate_json((run_dir / "report.json").read_text())
    assert report.profile == "quick"
    assert report.models == models_before
    keys = {entry.key for entry in load_config(config).datasets}
    assert {clip.dataset_id for clip in report.clips} == keys
    assert {c.dataset_id for c in report.clips if c.streaming} == keys
    assert {c.dataset_id for c in report.clips if c.file} == keys
    failed = {(f.dataset_id, f.row_id, f.route): f for f in report.failed}
    for clip in report.clips:
        for route, measured in (("streaming", clip.streaming), ("file", clip.file)):
            if measured is None:
                recorded = failed.get((clip.dataset_id, clip.row_id, route))
                assert recorded is not None, f"{clip.row_id}: no {route} result, not failed"
                assert recorded.message
    assert _models(service_url, service_key) == models_before


def test_a_wrong_service_key_stops_the_run_before_any_download(tmp_path, service_url):
    config = _config_with(tmp_path, OPEN_SETS)

    result = _eval(tmp_path, config, service_url, "not-the-service-key", hf_token=False)

    assert result.returncode == EXIT_SERVICE
    assert "ASR_EVAL_API_KEY" in result.stderr
    assert not (tmp_path / "hf-home").exists() or not any((tmp_path / "hf-home").iterdir())
    assert not (tmp_path / "results").exists()


def test_a_gated_set_without_a_token_exits_with_the_dataset_code_and_a_clear_message(
    tmp_path, service_url, service_key
):
    config = _config_with(tmp_path, (GATED_SET,))

    result = _eval(tmp_path, config, service_url, service_key, hf_token=False)

    assert result.returncode == EXIT_DATASET
    assert GATED_SET in result.stderr
    assert "HF_TOKEN" in result.stderr
    assert not (tmp_path / "results").exists()

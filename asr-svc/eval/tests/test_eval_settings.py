"""The tool's settings come from the environment only, and its secrets stay out of its output."""

import ast
import logging
import subprocess
from pathlib import Path

from eval.cli import main
from eval.settings import Settings
from fakes.probe_service import ProbeService, serving

EVAL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = EVAL_DIR.parents[1]
DISTINCTIVE_KEY = "key-7f3a91c2d4e85b60"
DISTINCTIVE_TOKEN = "hf_9d2c41ab77e0f3185c"


def _load() -> Settings:
    return Settings(_env_file=None)


def test_the_values_load_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASR_EVAL_URL", "http://asr.example:7434")
    monkeypatch.setenv("ASR_EVAL_API_KEY", DISTINCTIVE_KEY)
    monkeypatch.setenv("HF_TOKEN", DISTINCTIVE_TOKEN)
    monkeypatch.setenv("ASR_EVAL_RESULTS_DIR", str(tmp_path / "out"))

    settings = _load()

    assert (settings.url, settings.api_key, settings.hf_token, settings.results_dir) == (
        "http://asr.example:7434",
        DISTINCTIVE_KEY,
        DISTINCTIVE_TOKEN,
        tmp_path / "out",
    )


def test_the_defaults_are_the_services_own_port_and_the_git_ignored_results_dir(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    for name in ("ASR_EVAL_URL", "ASR_EVAL_API_KEY", "HF_TOKEN", "ASR_EVAL_RESULTS_DIR"):
        monkeypatch.delenv(name, raising=False)

    settings = _load()

    assert settings.url == "http://localhost:7700"
    assert settings.results_dir == REPO_ROOT / "asr-svc" / "eval" / "results"
    assert not settings.api_key
    assert not settings.hf_token
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", str(settings.results_dir / "x" / "report.json")],
        cwd=REPO_ROOT,
    )
    assert ignored.returncode == 0


def test_a_url_without_a_scheme_exits_2_with_one_line(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASR_EVAL_URL", "localhost:7700")

    code = main(["check"])

    err = capsys.readouterr().err
    assert code == 2
    assert "url" in err
    assert err.count("\n") == 1


def test_a_dotenv_file_in_the_working_directory_is_not_read(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ASR_EVAL_API_KEY", raising=False)
    (tmp_path / ".env").write_text(f"ASR_EVAL_API_KEY={DISTINCTIVE_KEY}\n")

    assert not Settings().api_key


def _reads_environment(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr in {"environ", "getenv", "putenv"}
    if isinstance(node, ast.ImportFrom) and node.module == "os":
        return bool({a.name for a in node.names} & {"environ", "getenv"})
    return False


def _environment_reads(source: str) -> list[int]:
    """The lines that reach for the environment."""
    return [node.lineno for node in ast.walk(ast.parse(source)) if _reads_environment(node)]


def test_the_scan_sees_each_way_of_reading_the_environment():
    source = "import os\nfrom os import getenv\nos.environ\nos.getenv('A')\nos.putenv\nos.path\n"
    assert sorted(_environment_reads(source)) == [2, 3, 4, 5]


def test_nothing_under_eval_reads_the_environment_directly(monkeypatch, tmp_path):
    # The settings must load first: the scan below is only meaningful once they do.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASR_EVAL_URL", "http://asr.example:7434")
    assert _load().url == "http://asr.example:7434"

    readers = []
    for path in sorted(EVAL_DIR.rglob("*.py")):
        if "tests" not in path.relative_to(EVAL_DIR).parts:
            name = path.relative_to(EVAL_DIR)
            readers += [f"{name}:{line}" for line in _environment_reads(path.read_text())]

    assert readers == []


def test_a_failed_run_leaks_neither_the_key_nor_the_token(
    monkeypatch, results_dir, tmp_path, capsys, caplog
):
    monkeypatch.setenv("ASR_EVAL_API_KEY", DISTINCTIVE_KEY)
    monkeypatch.setenv("HF_TOKEN", DISTINCTIVE_TOKEN)
    caplog.set_level(logging.DEBUG)

    with serving(ProbeService(accepted_key="a-different-key")) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)
        code = main(["check"])

    captured = capsys.readouterr()
    written = "".join(
        path.read_text(errors="replace") for path in tmp_path.rglob("*") if path.is_file()
    )
    everything = captured.out + captured.err + caplog.text + written
    assert code == 3
    assert DISTINCTIVE_KEY not in everything
    assert DISTINCTIVE_TOKEN not in everything

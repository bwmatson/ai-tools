"""The tool's tests are collected only when named, the way `poe eval-test` names them."""

import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
ROOT_PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())


def _collect(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def eval_test_command() -> list[str]:
    tasks = ROOT_PYPROJECT["tool"]["poe"]["tasks"]
    assert "eval-test" in tasks, "no `eval-test` poe task"
    return shlex.split(tasks["eval-test"]["cmd"])


def test_collecting_asr_svc_collects_nothing_from_eval(eval_test_command):
    assert "eval" in ROOT_PYPROJECT["tool"]["pytest"]["ini_options"]["norecursedirs"]

    result = _collect("asr-svc")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "asr-svc/eval/" not in result.stdout
    assert "asr-svc/tests/" in result.stdout


def test_collecting_the_eval_tests_as_poe_names_them_collects_the_tools_tests(eval_test_command):
    path = next(arg for arg in eval_test_command if arg.endswith("eval/tests"))
    flags = [
        arg for arg in eval_test_command[eval_test_command.index("pytest") + 1 :] if arg != path
    ]

    result = _collect(*flags, path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "asr-svc/eval/tests/test_preflight.py" in result.stdout
    assert "asr-svc/eval/tests/test_eval_settings.py" in result.stdout


def test_the_eval_task_is_outside_the_test_sequence():
    tasks = ROOT_PYPROJECT["tool"]["poe"]["tasks"]
    sequence = " ".join(step["cmd"] for step in tasks["test"]["sequence"])

    assert "eval-test" in tasks
    assert "eval" not in sequence

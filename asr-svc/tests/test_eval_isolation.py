"""The evaluation tool (`asr-svc/eval/`) is an optional extra that the service, its image,
its tests and CI never touch, and that does not touch the service's code.

Every test needs the `eval` extra to be declared: a check that nothing mentions the tool
means nothing before the tool exists.
"""

import ast
import re
import tomllib
from pathlib import Path

import pytest

ASR_SVC = Path(__file__).resolve().parent.parent
ROOT = ASR_SVC.parent
EVAL_DIR = ASR_SVC / "eval"
SRC_DIR = ASR_SVC / "src"
EVAL_MENTIONS = ("asr-svc/eval", "--extra eval", "--all-extras")


def _requirement_name(requirement: str) -> str:
    name = re.match(r"[A-Za-z0-9_.-]+", requirement.strip())
    assert name, requirement
    return re.sub(r"[-_.]+", "-", name.group()).lower()


def _imported_roots(path: Path) -> set[str]:
    roots = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


@pytest.fixture(scope="module")
def pyproject() -> dict:
    return tomllib.loads((ASR_SVC / "pyproject.toml").read_text())


@pytest.fixture(scope="module")
def eval_extra(pyproject) -> set[str]:
    """The distribution names in the `eval` extra."""
    extras = pyproject["project"].get("optional-dependencies", {})
    assert "eval" in extras, "asr-svc declares no `eval` extra"
    return {_requirement_name(requirement) for requirement in extras["eval"]}


def test_no_service_module_imports_eval(eval_extra):
    sources = sorted(SRC_DIR.rglob("*.py"))

    assert sources
    assert [str(p) for p in sources if "eval" in _imported_roots(p)] == []


def test_no_eval_module_imports_the_service(eval_extra):
    sources = sorted(EVAL_DIR.rglob("*.py"))

    assert sources
    assert [str(p) for p in sources if "src" in _imported_roots(p)] == []


@pytest.mark.parametrize(
    "path", [".github/workflows/ci.yml", "asr-svc/Dockerfile"], ids=["ci", "dockerfile"]
)
def test_ci_and_the_image_do_not_mention_the_tool(eval_extra, path):
    text = (ROOT / path).read_text()

    assert [m for m in EVAL_MENTIONS if m in text] == []


def test_the_dockerfile_selects_no_extra_and_copies_no_eval(eval_extra):
    text = (ASR_SVC / "Dockerfile").read_text()

    assert "--extra" not in text
    assert not re.search(r"^COPY .*\beval\b", text, re.MULTILINE)


def test_poe_test_does_not_run_the_tool(eval_extra):
    root = tomllib.loads((ROOT / "pyproject.toml").read_text())
    sequence = root["tool"]["poe"]["tasks"]["test"]["sequence"]

    assert [m for step in sequence for m in EVAL_MENTIONS if m in step["cmd"]] == []


def test_pytest_does_not_recurse_into_eval(eval_extra):
    root = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert "eval" in root["tool"]["pytest"]["ini_options"]["norecursedirs"]


def test_none_of_the_extras_packages_is_an_ordinary_dependency(pyproject, eval_extra):
    ordinary = {_requirement_name(r) for r in pyproject["project"]["dependencies"]}

    assert eval_extra
    assert eval_extra & ordinary == set()

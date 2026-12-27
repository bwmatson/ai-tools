import json
import subprocess

import pytest

pytest.importorskip("jsonschema", reason="needs the ml extra")
import httpx  # noqa: E402
from src.ml.settings import MlSettings  # noqa: E402
from src.ml.tune import backends  # noqa: E402
from src.models import Backend  # noqa: E402

SCHEMA = {"type": "object", "properties": {"metric": {"type": "number"}}, "required": ["metric"]}


def settings(**values) -> MlSettings:
    return MlSettings(_env_file=None, **values)


def test_claude_runs_with_no_tools_and_nothing_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, input=kwargs["input"])
        reply = {"result": "", "structured_output": {"metric": 0.5}}
        return subprocess.CompletedProcess(command, 0, json.dumps(reply), "")

    monkeypatch.setattr(backends.subprocess, "run", run)
    assert backends.ask(settings(), Backend.CLAUDE, "judge this", SCHEMA) == {"metric": 0.5}
    command = seen["command"]
    assert command[command.index("--tools") + 1] == ""
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(command)
    assert seen["input"] == "judge this"


def test_the_gateway_is_asked_by_alias_and_again_after_bad_json() -> None:
    replies = iter(["no idea", '<think>hm</think> {"metric": 1}'])
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": next(replies)}}]})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    keyed = settings(OBJECT_DETECTOR_LITELLM_KEY="k")
    assert backends.ask(keyed, Backend.LOCAL, "p", SCHEMA, client) == {"metric": 1}
    assert asked == ["local", "local"]


def test_a_missing_key_says_how_to_get_one() -> None:
    with pytest.raises(backends.BackendError, match="litellm-key.sh"):
        backends.ask(settings(), Backend.MODAL, "p")

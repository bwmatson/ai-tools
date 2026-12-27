"""Who AIDE asks: the installed Claude Code, or a model on shared-infra's gateway."""

import json
import re
import subprocess
import tempfile

import httpx
import jsonschema

from src.ml.settings import MlSettings
from src.models import Backend

TIMEOUT = 900
ATTEMPTS = 3
SYSTEM = "You tune the training of an object detector. Follow the instructions exactly."


class BackendError(RuntimeError):
    pass


def _claude(settings: MlSettings, prompt: str, schema: dict | None) -> str | dict:
    """`claude -p` with no tools, no MCP servers and nothing saved."""
    command = [
        "claude",
        "-p",
        "--safe-mode",
        "--tools",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--output-format",
        "json",
        "--system-prompt",
        SYSTEM,
    ]
    if schema:
        command += ["--json-schema", json.dumps(schema)]
    if settings.claude_model:
        command += ["--model", settings.claude_model]
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(
            command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT, cwd=empty
        )
    try:
        reply = json.loads(done.stdout)
    except ValueError as error:
        raise BackendError(f"claude -p failed: {(done.stderr or done.stdout)[:500]}") from error
    if done.returncode or reply.get("is_error"):
        raise BackendError(f"claude -p failed: {str(reply.get('result'))[:500]}")
    if not schema:
        return reply["result"]
    found = reply.get("structured_output")
    return found if found is not None else parse_json(reply["result"], schema)


def parse_json(text: str, schema: dict) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in the reply")
    value = json.loads(match.group(0))
    jsonschema.validate(value, schema)
    return value


def _gateway(
    settings: MlSettings, model: str, prompt: str, schema: dict | None, client: httpx.Client
) -> str | dict:
    key = settings.gateway_key.get_secret_value()
    if not key:
        raise BackendError(
            "OBJECT_DETECTOR_LITELLM_KEY is not set: run scripts/object-detector-litellm-key.sh"
        )
    if schema:
        prompt += f"\n\nReply with only a JSON object matching this schema:\n{json.dumps(schema)}"
    problem = None
    for _ in range(ATTEMPTS):
        response = client.post(
            f"{settings.gateway_url}/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": prompt},
                ],
            },
        )
        if response.is_error:
            raise BackendError(f"gateway {response.status_code}: {response.text[:500]}")
        text = response.json()["choices"][0]["message"]["content"] or ""
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
        if not schema:
            return text
        try:
            return parse_json(text, schema)
        except (ValueError, jsonschema.ValidationError) as error:
            problem = error
    raise BackendError(f"{model} did not reply with the JSON asked for: {problem}")


def ask(
    settings: MlSettings,
    backend: Backend,
    prompt: str,
    schema: dict | None = None,
    client: httpx.Client | None = None,
) -> str | dict:
    if backend == Backend.CLAUDE:
        return _claude(settings, prompt, schema)
    # `local` and `modal` are the gateway's model aliases.
    with client or httpx.Client(timeout=TIMEOUT) as http:
        return _gateway(settings, backend.value, prompt, schema, http)

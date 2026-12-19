"""`docker compose config` as parsed JSON, for tests that read the merged
configuration without starting anything."""

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

LIVE_PROJECT = "ai-tools"
DEV_PROJECT = "ai-tools-dev"


def compose_config(
    *files: str,
    project: str,
    env_file: Path,
) -> dict:
    env = dict(os.environ)
    cmd = ["docker", "compose", "-p", project, "--env-file", str(env_file)]
    for f in files:
        cmd += ["-f", str(REPO_ROOT / f)]
    cmd += ["config", "--format", "json"]
    result = subprocess.run(cmd, cwd=REPO_ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, f"{' '.join(cmd)} failed:\n{result.stderr}"
    return json.loads(result.stdout)

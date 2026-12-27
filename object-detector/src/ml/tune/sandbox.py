"""Running a script a model wrote: in a container with the GPU and nothing else.

No network, no credentials, no test photos, weights read-only. What comes back
is data only: predictions, which the host scores itself, and the settings used.
"""

import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

from src.ml.dataset import ANNOTATIONS, Snapshot, Split
from src.ml.score import Prediction, score
from src.models import TrainParams

IMAGE = "object-detector-sandbox"
DOCKERFILE = Path(__file__).parent / "sandbox"
MAX_OUTPUT_BYTES = 50_000_000
TAIL = 6000


class Trial(BaseModel):
    score: float | None = None
    settings: TrainParams | None = None
    output: str = ""
    seconds: float = 0
    error: str | None = None


def command(name: str, snapshot: Path, work: Path, weights: Path, user: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        f"--name={name}",
        "--gpus=all",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=512",
        "--memory=24g",
        "--shm-size=8g",
        "--read-only",
        "--tmpfs=/tmp:size=4g,exec",  # triton loads what it compiles there
        f"--user={user}",
        # Train and validation only: the test photos are never mounted.
        f"--volume={snapshot / Split.TRAIN}:/input/train:ro",
        f"--volume={snapshot / Split.VALID}:/input/valid:ro",
        f"--volume={weights}:/weights:ro",
        f"--volume={work}:/working",
        IMAGE,
        "python",
        "/working/solution.py",
    ]


def build() -> None:
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(DOCKERFILE)], check=True)


def _read(path: Path, kind: type):
    # The script owns this folder: a link could point anywhere on the host.
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_OUTPUT_BYTES:
        raise ValueError(f"{path.name} is missing or not a plain file of a sensible size")
    return TypeAdapter(kind).validate_json(path.read_bytes())


def read_results(work: Path, snapshot: Snapshot) -> tuple[float, TrainParams]:
    predictions = _read(work / "predictions.json", list[Prediction])
    settings = _read(work / "settings.json", TrainParams)
    found = score(snapshot.path / Split.VALID / ANNOTATIONS, predictions)
    return found.map50_95, settings


def run(code: str, snapshot: Snapshot, work: Path, weights: Path, timeout: int, user: str) -> Trial:
    work.mkdir(parents=True)
    (work / "solution.py").write_text(code)
    name = f"od-sandbox-{uuid.uuid4().hex[:12]}"
    started = time.monotonic()
    log = work.parent / f"{work.name}.log"  # outside what the script can write
    error = None
    with open(log, "wb") as out:
        try:
            done = subprocess.run(
                command(name, snapshot.path, work, weights, user),
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
            if done.returncode:
                error = f"the script exited with {done.returncode}"
        except subprocess.TimeoutExpired:
            error = f"stopped after {timeout}s"
        finally:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            shutil.rmtree(work / "run", ignore_errors=True)  # its checkpoints
    with open(log, "rb") as out:
        out.seek(max(log.stat().st_size - TAIL, 0))
        output = out.read().decode(errors="replace")
    trial = Trial(output=output, seconds=time.monotonic() - started, error=error)
    if error is None:
        try:
            value, settings = read_results(work, snapshot)
        except (ValueError, ValidationError, json.JSONDecodeError) as problem:
            return trial.model_copy(update={"error": f"unusable results: {problem}"[:500]})
        trial = trial.model_copy(update={"score": value, "settings": settings})
    return trial

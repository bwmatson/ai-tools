"""When the worker writes files: between jobs, and while one runs."""

import subprocess
import sys

import pytest
from src.ml import main
from src.ml.settings import MlSettings
from src.models import JobStatus


def test_files_are_written_while_a_job_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    class Running:
        def job(self, job_id: int):
            return type("Job", (), {"status": JobStatus.RUNNING})

    monkeypatch.setattr(main, "IDLE_SECONDS", 0.05)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    written = []
    assert main.wait_for(child, Running(), 1, lambda: written.append(1)) == 0
    assert written


def test_a_worker_stays_a_while_after_writing_and_survives_a_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    clock = [0.0]
    outcomes = iter([True, RuntimeError("no such route")])

    def write(*_) -> bool:
        found = next(outcomes, False)
        if isinstance(found, Exception):
            raise found
        return found

    class Idle:
        def __init__(self, _: str) -> None: ...

        def jobs(self) -> list:
            return []

        def claim(self) -> None:
            return None

    monkeypatch.setattr(main, "Api", Idle)
    monkeypatch.setattr(main, "write_files", write)
    monkeypatch.setattr(main.signal, "signal", lambda *_: None)
    monkeypatch.setattr(main.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(main.time, "sleep", lambda _: clock.__setitem__(0, clock[0] + 100))

    main.worker(MlSettings(OBJECT_DETECTOR_DATA_DIR=tmp_path, _env_file=None), until_idle=True)

    assert clock[0] == main.STAY_SECONDS

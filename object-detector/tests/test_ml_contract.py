"""What the worker does around its jobs: its loop, ordering photos, and bad files."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from src import folders
from src.ml import dataset, detector, jobs, main, priority, similar
from src.ml.settings import MlSettings
from src.models import Box, Embedder, ImageRecord, JobStatus, PrioritiseParams, Project


class Api:
    """A queue: `claims` are given out in turn, then nothing."""

    def __init__(self, claims=(), jobs=(), status=JobStatus.DONE) -> None:
        self.claims, self.queued, self.status = list(claims), list(jobs), status
        self.updates: list[tuple[int, JobStatus, str]] = []

    def jobs(self):
        return self.queued

    def claim(self):
        found = self.claims.pop(0) if self.claims else None
        if isinstance(found, Exception):
            raise found
        return found

    def job(self, job_id: int):
        return SimpleNamespace(status=self.status)

    def update_job(self, job_id: int, update) -> None:
        self.updates.append((job_id, update.status, update.message))


def work(monkeypatch, tmp_path: Path, api: Api, wait) -> tuple[list, list]:
    """A worker run until idle, with its job processes recorded, not started."""
    started, slept = [], []

    def popen(command, **_):
        started.append(command[-2:])
        return SimpleNamespace()

    monkeypatch.setattr(main, "Api", lambda _: api)
    monkeypatch.setattr(main, "write_files", lambda *_: False)
    monkeypatch.setattr(main, "wait_for", wait)
    monkeypatch.setattr(main.subprocess, "Popen", popen)
    monkeypatch.setattr(main.signal, "signal", lambda *_: None)
    monkeypatch.setattr(main.time, "sleep", slept.append)
    settings = MlSettings(OBJECT_DETECTOR_DATA_DIR=tmp_path, _env_file=None)
    main.worker(settings, until_idle=True)
    return started, slept


def job(job_id: int = 7):
    return SimpleNamespace(id=job_id, kind="similar", status=JobStatus.RUNNING)


def test_jobs_left_running_are_failed_and_a_claimed_one_runs(monkeypatch, tmp_path) -> None:
    done = SimpleNamespace(id=2, status=JobStatus.DONE)
    api = Api(claims=[RuntimeError("restarting"), job()], jobs=[job(1), done])

    started, slept = work(monkeypatch, tmp_path, api, lambda *_: 0)

    assert api.updates == [(1, JobStatus.FAILED, "the worker was restarted")]
    assert started == [["job", "7"]]
    assert slept == [10]
    assert (tmp_path / "jobs" / "7.log").exists()


@pytest.mark.parametrize("status, failed", [(JobStatus.RUNNING, True), (JobStatus.DONE, False)])
def test_a_process_that_dies_fails_its_job(monkeypatch, tmp_path, status, failed) -> None:
    api = Api(claims=[job()], status=status)

    work(monkeypatch, tmp_path, api, lambda *_: 3)

    message = "the job's process ended with 3; see data/jobs/7.log"
    assert api.updates == ([(7, JobStatus.FAILED, message)] if failed else [])


def test_an_interrupted_worker_stops_its_job(monkeypatch, tmp_path) -> None:
    def interrupted(*_):
        raise KeyboardInterrupt

    api = Api(claims=[job()])
    started = []
    child = SimpleNamespace(stopped=False)
    monkeypatch.setattr(main, "Api", lambda _: api)
    monkeypatch.setattr(main, "write_files", lambda *_: False)
    monkeypatch.setattr(main, "wait_for", interrupted)
    monkeypatch.setattr(main, "stop", lambda found: started.append(found))
    monkeypatch.setattr(main.subprocess, "Popen", lambda *_, **__: child)
    monkeypatch.setattr(main.signal, "signal", lambda *_: None)

    with pytest.raises(KeyboardInterrupt):
        main.worker(MlSettings(OBJECT_DETECTOR_DATA_DIR=tmp_path, _env_file=None), until_idle=True)
    assert started == [child] and api.updates == []


def test_waiting_goes_on_while_the_app_is_away(monkeypatch) -> None:
    answers = [RuntimeError("away"), SimpleNamespace(status=JobStatus.RUNNING)]

    def answer(_):
        found = answers.pop(0) if answers else SimpleNamespace(status=JobStatus.RUNNING)
        if isinstance(found, Exception):
            raise found
        return found

    def fail() -> None:
        raise RuntimeError("no files")

    monkeypatch.setattr(main, "IDLE_SECONDS", 0.05)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.4)"])

    assert main.wait_for(child, SimpleNamespace(job=answer), 1, fail) == 0
    assert not answers


def records(root: Path, count: int) -> list[ImageRecord]:
    for n in range(count):
        Image.new("RGB", (20, 10), (n * 40, 0, 0)).save(root / f"{n}.png")
    return [ImageRecord(id=n, position=n, path=f"{n}.png", done=n == 0) for n in range(count)]


class Ordering:
    def __init__(self, monkeypatch, tmp_path: Path, images, champion: bool) -> None:
        self.said: list[tuple[str, float | None]] = []
        self.ordered: list[int] = []
        self.doubts: dict | None = None
        found = SimpleNamespace(version="2") if champion else None
        registry = SimpleNamespace(Registry=lambda _: SimpleNamespace(champion=lambda _: found))
        monkeypatch.setitem(sys.modules, "src.ml.registry", registry)
        embedder = SimpleNamespace(key="e", embed=lambda photos: [[1.0, 0.0] for _ in photos])
        monkeypatch.setattr(jobs.vision, "embedder", lambda _: embedder)

        def find(path, floor):
            if path.name == "2.png":
                raise OSError("unreadable")
            return []

        source = SimpleNamespace(detector=SimpleNamespace(find=find), usual={"cat": 0.5})
        monkeypatch.setattr(jobs, "_source", lambda *_: source)

        def order(waiting, known, doubts):
            self.doubts = doubts
            return sorted(waiting, reverse=True)

        monkeypatch.setattr(priority, "order", order)
        project = Project(id=1, name="p", folder="f", classes=["cat"], images=4, done=1)
        self.context = SimpleNamespace(
            api=SimpleNamespace(
                project=lambda _: project,
                images=lambda _: images,
                prioritise=lambda _, positions: self.ordered.extend(positions),
            ),
            root=folders.Root(path=tmp_path),
            gpu=SimpleNamespace(acquire=lambda _: None),
            settings=SimpleNamespace(tracking_uri="", infer_free_mib=0, embedder=Embedder.DINOV2),
            say=lambda message, progress=None: self.said.append((message, progress)),
        )

    def result(self) -> dict:
        return jobs.prioritise(self.context, PrioritiseParams(project_id=1))


def test_photos_are_ordered_with_unreadable_ones_last(monkeypatch, tmp_path) -> None:
    images = records(tmp_path, 4)
    (tmp_path / "1.png").write_bytes(b"broken")
    run = Ordering(monkeypatch, tmp_path, images, champion=False)

    assert run.result() == {"ordered": 3, "by": "how different they are from the labelled ones"}
    assert run.ordered == [3, 2, 1]
    assert run.doubts is None
    assert run.said == [("looked at 4 of 4 images", 1.0)]


def test_a_champion_is_asked_about_every_waiting_photo(monkeypatch, tmp_path) -> None:
    run = Ordering(monkeypatch, tmp_path, records(tmp_path, 4), champion=True)

    assert run.result() == {
        "ordered": 3,
        "by": "how unsure the champion (version 2) is, then how different they are from "
        "the labelled ones",
    }
    assert run.doubts == {"1.png": 0, "3.png": 0}
    assert run.said == [
        ("looked at 4 of 4 images", 0.5),
        ("asked the champion about 3 of 3 images", 1.0),
    ]


def test_nothing_to_order(monkeypatch, tmp_path) -> None:
    run = Ordering(monkeypatch, tmp_path, records(tmp_path, 1), champion=False)

    assert run.result() == {"ordered": 0, "by": "every photo is labelled"}


def test_one_unreadable_photo_does_not_lose_its_batch(tmp_path: Path) -> None:
    records(tmp_path, 3)
    calls, looked = [], []

    def embed(paths):
        calls.append([p.name for p in paths])
        if any(p.name == "1.png" for p in paths):
            raise OSError("unreadable")
        return [[float(p.stem)] for p in paths]

    root = folders.Root(path=tmp_path)
    cache = similar.Cache(root, "m")
    names = ["0.png", "1.png", "2.png", "gone.png"]

    def vectors():
        return similar.vectors(root, names, cache, embed, lambda *a: looked.append(a))

    assert vectors() == {"0.png": [0.0], "2.png": [2.0]}
    assert calls == [["0.png", "1.png", "2.png"], ["0.png"], ["1.png"], ["2.png"]]
    assert looked == [(3, 3)]
    assert vectors() == {"0.png": [0.0], "2.png": [2.0]}
    assert calls[-1] == ["1.png"] and looked[-1] == (1, 1)


def test_a_snapshot_needs_photos_that_differ(tmp_path: Path) -> None:
    box = Box(class_name="cat", x=1, y=1, width=5, height=5)
    images = []
    for n in range(3):
        Image.new("RGB", (20, 10)).save(tmp_path / f"{n}.png")
        images.append(
            ImageRecord(id=n, position=n, path=f"{n}.png", done=True, boxes=[box], width=20)
        )
    root = folders.Root(path=tmp_path)

    with pytest.raises(ValueError, match="all look the same"):
        dataset.snapshot(root, tmp_path / "data", 1, ["cat"], images)
    with pytest.raises(ValueError, match="at least 3 images"):
        dataset.snapshot(root, tmp_path / "data", 1, ["cat"], images[:2])
    assert not (tmp_path / "data").exists()


def test_epochs_are_read_from_the_metrics(tmp_path: Path) -> None:
    assert detector.epoch_metrics(tmp_path) == {}
    (tmp_path / "metrics.csv").write_text("epoch,step,loss,map\n0,1,0.5,\n0,2,,0.1\n1,3,0.4,0.2\n")

    assert detector.epoch_metrics(tmp_path) == {
        0: {"loss": 0.5, "map": 0.1},
        1: {"loss": 0.4, "map": 0.2},
    }

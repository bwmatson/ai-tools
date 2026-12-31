"""A whole suggest run: what it says, what it sends and in what order, and what a
run of training leaves behind."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.ml import jobs
from src.ml.merge import Candidate
from src.models import Box, Finder, ImageRecord, Project, SuggestParams, TrainParams
from test_evaluation import Run

SEEN = Box(class_name="cat", x=0, y=0, width=20, height=20, suggested=True, score=0.9)
MINE = Box(class_name="cat", x=0, y=0, width=20, height=20)


class Source:
    """Finds `SEEN` on every photo but the unreadable ones."""

    key, label, floor_asked = "model", "a model", 0.5
    usual = thresholds = {"cat": 0.5, "dog": 0.5}
    share = 1
    words = {"cat": "cat"}

    def __init__(self, found: bool = True) -> None:
        self.found = found
        self.detector = self

    def signature_for(self, looked) -> str:
        return "sig"

    def floor(self, wanted):
        return 0.5

    def find(self, path: Path, looked):
        if path.name == "1.png":
            raise OSError("unreadable")
        # As the detector, for a champion's look at a finished photo.
        if isinstance(looked, float):
            return [(SEEN, 0.9)]
        return [SEEN] if self.found else []

    def candidates(self, path: Path, floor: float):
        if path.name == "1.png":
            raise OSError("unreadable")
        return [Candidate(class_name="cat", score=0.9, x1=0, y1=0, x2=20, y2=20)]

    def boxes(self, found):
        return [SEEN]


def run(monkeypatch, tmp_path: Path, images, champion: bool = False, found: bool = True, **params):
    sent: list[tuple] = []
    version = SimpleNamespace(version="2") if champion else None
    registry = SimpleNamespace(Registry=lambda _: SimpleNamespace(champion=lambda _: version))
    monkeypatch.setitem(sys.modules, "src.ml.registry", registry)
    monkeypatch.setattr(jobs.folders, "image_path", lambda root, path: Path(path))
    monkeypatch.setattr(jobs.folders, "image_size", lambda path: (100, 50))
    monkeypatch.setattr(jobs, "_source", lambda *_: Source(found))
    project = Project(id=1, name="p", folder="f", classes=["cat", "dog"], images=1, done=0)
    context = SimpleNamespace(
        api=SimpleNamespace(
            project=lambda _: project,
            images=lambda _: images,
            suggest=lambda _, position, boxes, by: sent.append(("suggest", position, by)) or True,
            score=lambda _, position, boxes: sent.append(("score", position, boxes[0].score)),
            find=lambda _, position, findings, by: sent.append(
                ("find", position, [f.class_name for f in findings], by)
            ),
        ),
        root=None,
        gpu=SimpleNamespace(acquire=lambda _: None),
        settings=SimpleNamespace(tracking_uri="", data_dir=tmp_path, finder=Finder.OWLV2),
        say=lambda message, progress=None: sent.append(("say", message, progress)),
    )
    return jobs.suggest(context, SuggestParams(project_id=1, **params)), sent


def photo(n: int, **more) -> ImageRecord:
    return ImageRecord(id=n, position=n, path=f"{n}.png", width=100, height=50, **more)


def test_a_run_searches_then_checks(monkeypatch, tmp_path) -> None:
    images = [photo(n) for n in range(6)] + [photo(6, done=True, boxes=[MINE])]

    result, sent = run(monkeypatch, tmp_path, images, champion=True)

    assert result == {
        "images": 5,
        "boxes": 5,
        "model": "a model",
        "searched": 6,
        "left": 0,
        "checked": 1,
        "findings": 0,
    }
    assert [s[:2] for s in sent] == [
        ("suggest", 0),
        ("suggest", 2),
        ("suggest", 3),
        ("suggest", 4),
        ("say", "5 of 6 images"),
        ("suggest", 5),
        ("say", "6 of 6 images"),
        ("score", 6),
        ("find", 6),
        ("say", "checked 1 of 1 labelled images"),
    ]
    assert [s[2] for s in sent if s[0] == "say"] == [5 / 7, 6 / 7, 1.0]
    assert sent[-3:-1] == [("score", 6, 0.9), ("find", 6, [], "")]


def test_a_search_that_stops_still_checks(monkeypatch, tmp_path) -> None:
    images = [photo(n) for n in range(30)] + [photo(30, done=True, boxes=[MINE])]

    result, _ = run(monkeypatch, tmp_path, images, champion=True, found=False)

    assert result["stopped"] == (
        "no box on any of 10 photos spread across the folder, so the other 20 weren't "
        "searched; the model may need more labelled photos"
    )
    assert (result["searched"], result["left"], result["checked"]) == (10, 20, 1)


def test_labels_without_a_box_are_looked_for_without_a_champion(monkeypatch, tmp_path) -> None:
    labels = {"cat": [""]}
    images = [photo(n, done=True, labels=labels) for n in range(3)]
    images.append(photo(3, done=True, labels=labels, suggested_by="sig"))

    result, sent = run(monkeypatch, tmp_path, images, limit=3)

    assert (result["searched"], result["checked"], result["findings"]) == (0, 3, 2)
    assert [s for s in sent if s[0] == "find"] == [
        ("find", 0, ["cat"], "sig"),
        ("find", 2, ["cat"], "sig"),
    ]


def test_nothing_to_do_needs_no_model(monkeypatch, tmp_path) -> None:
    result, sent = run(monkeypatch, tmp_path, [photo(0, done=True)])

    assert result == {"images": 0, "boxes": 0, "model": "none needed"}
    assert sent == []


def test_a_trial_skips_what_cannot_be_read(monkeypatch, tmp_path) -> None:
    images = [photo(0), photo(1), photo(2)]

    result, sent = run(monkeypatch, tmp_path, images, trial=True)

    assert [p["position"] for p in result["trial"]] == [0, 2]
    assert [s[1] for s in sent] == ["tried 1 of 3 images", "tried 3 of 3 images"]


@pytest.mark.parametrize("breaks", [False, True])
def test_training_scores_records_and_tidies_up(monkeypatch, tmp_path, breaks: bool) -> None:
    training = Run(monkeypatch, tmp_path, champion=True, breaks=breaks)
    said = []
    training.context.say = lambda message, progress=None: said.append((message, progress))
    output = tmp_path / "runs" / "1"
    output.mkdir(parents=True)
    for name in ("a.pth", "b.ckpt", "metrics.csv"):
        (output / name).write_text("")

    result = training.result()

    assert list(result) == [
        "version",
        "run_id",
        "dataset",
        "valid_map50_95",
        "valid_map50",
        "test_map50_95",
        "test_map50",
        "evaluation",
    ]
    assert (result["version"], result["run_id"], result["dataset"]) == ("4", "r", "h")
    assert sorted(result["evaluation"]) == (["new"] if breaks else ["champion", "new"])
    assert [p.name for p in output.iterdir()] == ["metrics.csv"]
    assert said[:2] == [
        ("training on snapshot h: 20 train, 9 valid, 9 test photos", None),
        ("scoring", 0.95),
    ]
    assert said[-1][0].startswith(
        "could not compare it with the champion" if breaks else "scoring the champion"
    )
    project_id, classes, logged, epochs, final, best, thresholds = training.recorded
    assert (project_id, classes, thresholds) == (1, ["cat", "dog"], {"cat": 0.7})
    assert logged == {**TrainParams().model_dump(mode="json"), "dataset_hash": "h"}
    assert (epochs, best.name) == ({}, "new.pth")


def test_an_unreadable_finished_photo_is_passed_over(monkeypatch, tmp_path) -> None:
    images = [photo(1, done=True, boxes=[MINE]), photo(2, done=True, boxes=[MINE])]

    result, sent = run(monkeypatch, tmp_path, images, champion=True)

    assert (result["checked"], result["findings"]) == (2, 0)
    assert [s[:2] for s in sent] == [
        ("score", 2),
        ("find", 2),
        ("say", "checked 2 of 2 labelled images"),
    ]

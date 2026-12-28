"""A new model is compared with the champion on the same photos."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.ml import jobs
from src.ml.dataset import Snapshot, Split
from src.ml.score import ClassScore, Score
from src.models import TrainParams


def scored(threshold: float, boxes: int = 40) -> Score:
    own = ClassScore(
        boxes=boxes, map50_95=0.5, map50=0.6, threshold=threshold, precision=1, recall=1, f1=1
    )
    return Score(map50_95=0.5, map50=0.6, photos=9, classes={"cat": own})


class Run:
    def __init__(self, monkeypatch, tmp_path: Path, champion: bool, breaks: bool = False) -> None:
        self.evaluated: list[tuple[str, str, dict | None]] = []
        self.recorded: list = []
        run = self

        class Detector:
            def __init__(self, checkpoint, classes, data) -> None:
                self.name = checkpoint.name

            def evaluate(self, split, thresholds=None):
                if breaks and self.name == "old.pth":
                    raise RuntimeError("unreadable")
                run.evaluated.append((self.name, split.name, thresholds))
                return scored(0.7)

        class Registry:
            def __init__(self, uri) -> None: ...

            def champion(self, project_id):
                return SimpleNamespace(version="3") if champion else None

            def fetch(self, version, into):
                return SimpleNamespace(
                    checkpoint=Path("old.pth"), classes=["cat"], thresholds={"cat": 0.3}
                )

            def record(self, *args):
                run.recorded = list(args)
                return SimpleNamespace(version="4", run_id="r")

        detector = SimpleNamespace(
            Detector=Detector, train=lambda *_: Path("new.pth"), epoch_metrics=lambda _: {}
        )
        monkeypatch.setitem(sys.modules, "src.ml.detector", detector)
        monkeypatch.setattr("src.ml.detector", detector, raising=False)
        monkeypatch.setitem(sys.modules, "src.ml.registry", SimpleNamespace(Registry=Registry))
        self.context = SimpleNamespace(
            settings=SimpleNamespace(tracking_uri="", data_dir=tmp_path),
            job=SimpleNamespace(id=1),
            say=lambda *_: None,
        )
        self.snapshot = Snapshot(
            path=tmp_path,
            hash="h",
            classes=["cat", "dog"],
            counts={Split.TRAIN: 20, Split.VALID: 9, Split.TEST: 9},
        )

    def result(self) -> dict:
        return jobs.train_and_register(self.context, 1, TrainParams(), self.snapshot)


def test_both_models_are_scored_on_the_test_photos_at_their_own_thresholds(
    monkeypatch, tmp_path
) -> None:
    run = Run(monkeypatch, tmp_path, champion=True)

    result = run.result()

    assert run.evaluated == [
        ("new.pth", "valid", None),
        # The dog had nothing to choose a threshold by.
        ("new.pth", "test", {"cat": 0.7, "dog": 0.4}),
        ("old.pth", "test", {"cat": 0.3, "dog": 0.4}),
    ]
    assert run.recorded[-1] == {"cat": 0.7}
    assert result["evaluation"]["champion"]["version"] == "3"


@pytest.mark.parametrize(("champion", "breaks"), [(False, False), (True, True)])
def test_a_model_is_registered_with_no_champion_to_compare(
    monkeypatch, tmp_path, champion, breaks
) -> None:
    result = Run(monkeypatch, tmp_path, champion, breaks).result()

    assert result["version"] == "4"
    assert set(result["evaluation"]) == {"new"}

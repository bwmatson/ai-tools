import sys
from types import SimpleNamespace

import pytest
from src.ml import jobs
from src.models import ImageRecord, SuggestParams


def test_the_pilot_is_spread_across_the_photos_and_none_are_lost() -> None:
    ordered = jobs.pilot_first(list(range(100)))

    assert ordered[: jobs.PILOT] == list(range(0, 100, 10))
    assert sorted(ordered) == list(range(100))


def test_a_search_that_boxes_nothing_in_the_pilot_stops(monkeypatch, tmp_path) -> None:
    searched = []

    class Finder:
        def __init__(self, classes: list[str], finder: str) -> None: ...

        def find(self, path):
            searched.append(path)
            return []

    registry = SimpleNamespace(Registry=lambda _: SimpleNamespace(champion=lambda _: None))
    monkeypatch.setitem(sys.modules, "src.ml.registry", registry)
    monkeypatch.setitem(sys.modules, "src.ml.by_name", SimpleNamespace(NameFinder=Finder))
    monkeypatch.setattr(jobs.folders, "image_path", lambda root, path: path)
    images = [
        ImageRecord(id=n, position=n, path=f"{n}.jpg", done=False, boxes=[]) for n in range(30)
    ]
    context = SimpleNamespace(
        api=SimpleNamespace(
            project=lambda _: SimpleNamespace(classes=["cat"]),
            images=lambda _: images,
            suggest=lambda *_: True,
        ),
        root=None,
        gpu=SimpleNamespace(acquire=lambda _: None),
        settings=SimpleNamespace(
            tracking_uri="", data_dir=tmp_path, infer_free_mib=0, finder="owlv2"
        ),
        say=lambda *_: None,
    )

    with pytest.raises(jobs.NothingFoundError, match="other 20 weren't searched"):
        jobs.suggest(context, SuggestParams(project_id=1))

    assert len(searched) == jobs.PILOT

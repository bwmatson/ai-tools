import sys
from types import SimpleNamespace

import pytest
from src.ml import jobs, sources
from src.models import Finder, ImageRecord, Project, SuggestParams

PROJECT = Project(id=1, name="p", folder="f", classes=["cat"], images=30, done=0)


def test_the_pilot_is_spread_across_the_photos_and_none_are_lost() -> None:
    ordered = jobs.pilot_first(list(range(100)))

    assert ordered[: jobs.PILOT] == list(range(0, 100, 10))
    assert sorted(ordered) == list(range(100))


def test_a_search_that_boxes_nothing_in_the_pilot_stops(monkeypatch, tmp_path) -> None:
    searched = []

    class Finds:
        THRESHOLD = 0.3

        def candidates(self, image, floor):
            searched.append(image)
            return []

    registry = SimpleNamespace(Registry=lambda _: SimpleNamespace(champion=lambda _: None))
    monkeypatch.setitem(sys.modules, "src.ml.registry", registry)
    monkeypatch.setattr(sources.vision, "finder", lambda name, words: Finds())
    monkeypatch.setattr(sources, "open_upright", lambda path: path)
    monkeypatch.setattr(jobs.folders, "image_path", lambda root, path: path)
    images = [
        ImageRecord(id=n, position=n, path=f"{n}.jpg", done=False, boxes=[]) for n in range(30)
    ]
    context = SimpleNamespace(
        api=SimpleNamespace(
            project=lambda _: PROJECT,
            images=lambda _: images,
            suggest=lambda *_: True,
        ),
        root=None,
        gpu=SimpleNamespace(acquire=lambda _: None),
        settings=SimpleNamespace(
            tracking_uri="", data_dir=tmp_path, infer_free_mib=0, clue_share=1, finder=Finder.OWLV2
        ),
        say=lambda *_: None,
    )

    with pytest.raises(jobs.NothingFoundError, match="other 20 weren't searched"):
        jobs.suggest(context, SuggestParams(project_id=1))

    assert len(searched) == jobs.PILOT

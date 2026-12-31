"""Suggesting boxes: which photos, with what thresholds, and trying it first."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from src.ml import jobs, sources
from src.ml.merge import Candidate
from src.models import Box, ClassHint, Finder, ImageRecord, Mode, ModeKind, Project, SuggestParams

BOX = {"class_name": "cat", "x": 1, "y": 2, "width": 30, "height": 20}


class Finds:
    """A model that sees a cat (0.6) and, apart from it, a dog (0.4) everywhere."""

    THRESHOLD = 0.5

    def candidates(self, image, floor):
        cat = Candidate(class_name="cat", score=0.6, x1=0, y1=0, x2=20, y2=20)
        dog = Candidate(class_name="dog", score=0.4, x1=50, y1=0, x2=70, y2=20)
        return [c for c in (cat, dog) if c.score >= floor]


class Stack:
    """The app and the models, as far as a suggest job sees them."""

    def __init__(self, monkeypatch, tmp_path: Path, count: int) -> None:
        for n in range(count):
            Image.new("RGB", (100, 50)).save(tmp_path / f"{n}.png")
        self.images = [ImageRecord(id=n, position=n, path=f"{n}.png") for n in range(count)]
        self.project = Project(
            id=1, name="p", folder="f", classes=["cat", "dog"], images=count, done=0
        )
        self.words: list[dict] = []
        registry = SimpleNamespace(Registry=lambda _: SimpleNamespace(champion=lambda _: None))
        monkeypatch.setitem(sys.modules, "src.ml.registry", registry)
        monkeypatch.setattr(jobs.folders, "image_path", lambda root, path: tmp_path / path)
        monkeypatch.setattr(
            sources.vision, "finder", lambda name, words: self.words.append(words) or Finds()
        )
        self.context = SimpleNamespace(
            api=SimpleNamespace(
                project=lambda _: self.project,
                images=lambda _: self.images,
                suggest=self.put,
                find=self.doubt,
            ),
            root=None,
            gpu=SimpleNamespace(acquire=lambda _: None),
            settings=SimpleNamespace(
                tracking_uri="",
                data_dir=tmp_path,
                infer_free_mib=0,
                finder=Finder.OWLV2,
                clue_share=1,
            ),
            say=lambda *_: None,
        )

    def put(self, _, position, boxes, by) -> bool:
        changed = {"boxes": boxes, "suggested_by": by}
        self.images[position] = self.images[position].model_copy(update=changed)
        return True

    def doubt(self, _, position, findings, by) -> None:
        changed = {"findings": findings, "suggested_by": by}
        self.images[position] = self.images[position].model_copy(update=changed)

    def run(self, **params) -> dict:
        return jobs.suggest(self.context, SuggestParams(project_id=1, **params))


@pytest.fixture
def stack(monkeypatch, tmp_path) -> Stack:
    return Stack(monkeypatch, tmp_path, 20)


def test_a_second_run_goes_on_to_the_photos_the_first_left(stack: Stack) -> None:
    first = stack.run(limit=12)
    seen = {i.position for i in stack.images if i.suggested_by}
    second = stack.run(limit=12)

    assert (first["images"], first["left"]) == (12, 8)
    assert len(seen) == 12
    assert (second["images"], second["left"]) == (8, 0)
    assert all(i.suggested_by for i in stack.images)
    assert stack.run()["searched"] == 0


def test_a_run_can_keep_to_the_projects_mode(stack: Stack) -> None:
    stack.images[3] = stack.images[3].model_copy(update={"mode_rank": 0})
    stack.images[7] = stack.images[7].model_copy(update={"mode_rank": 1})
    # Every photo is in this one, though none is ranked.
    assert stack.run(mode_only=True, limit=1)["left"] == 19

    mode = Mode(kind=ModeKind.LABEL, labels=["cat"])
    stack.project = stack.project.model_copy(update={"mode": mode})
    assert stack.run(mode_only=True)["searched"] == 2
    assert stack.run()["searched"] == 17


def test_other_words_or_thresholds_search_the_photos_again(stack: Stack) -> None:
    stack.run()
    hints = {"dog": ClassHint(prompt="a small brown dog", thresholds={"owlv2": 0.3})}
    stack.project = stack.project.model_copy(update={"class_hints": hints})

    again = stack.run()

    assert stack.words[-1] == {"cat": "cat", "dog": "a small brown dog"}
    assert again["searched"] == 20
    assert {b.class_name for b in stack.images[0].boxes} == {"cat", "dog"}


def test_a_threshold_belongs_to_one_model(stack: Stack) -> None:
    hints = {"dog": ClassHint(thresholds={"champion-3": 0.1})}
    stack.project = stack.project.model_copy(update={"class_hints": hints})

    stack.run()

    assert [b.class_name for b in stack.images[0].boxes] == ["cat"]


def test_a_trial_shows_doubtful_boxes_and_leaves_the_photos_alone(stack: Stack) -> None:
    result = stack.run(trial=True, hints={"cat": ClassHint(prompt="a cat")})

    assert len(result["trial"]) == jobs.TRIAL
    assert [b["class_name"] for b in result["trial"][0]["boxes"]] == ["cat", "dog"]
    assert result["trial"][0]["width"] == 100
    assert (result["key"], result["thresholds"]) == ("owlv2", {"cat": 0.5, "dog": 0.5})
    assert result["prompts"]["cat"] == "a cat"
    assert not any(i.boxes or i.suggested_by for i in stack.images)


def test_hints_are_kept_and_searched_photos_counted(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    hints = {"cat": {"prompt": "  a tabby  cat ", "thresholds": {"owlv2": 0.3}}}

    saved = client.put(f"{url}/hints", json={"hints": hints}).json()

    assert saved["class_hints"]["cat"] == {
        "prompt": "a tabby cat",
        "thresholds": {"owlv2": 0.3},
        "aliases": [],
    }
    assert client.put(f"{url}/hints", json={"hints": {"cow": {}}}).status_code == 422
    bad = {"cat": {"thresholds": {"owlv2": 2}}}
    assert client.put(f"{url}/hints", json={"hints": bad}).status_code == 422

    before = client.get(url).json()["unsearched"]
    # Nothing found is remembered too.
    client.put(f"{url}/images/0/suggestions", json={"boxes": [], "by": "owlv2 abc"})
    assert client.get(url).json()["unsearched"] == before - 1
    assert client.get(f"{url}/images/0").json()["suggested_by"] == "owlv2 abc"
    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True})
    assert client.get(f"{url}/images/0").json()["suggested_by"] == "owlv2 abc"


def label(stack: Stack, position: int, *labels: str, **more) -> None:
    changed = {"labels": {name: [""] for name in labels}, **more}
    stack.images[position] = stack.images[position].model_copy(update=changed)


def suggested(stack: Stack, position: int) -> list[tuple[str, bool]]:
    return [(b.class_name, b.from_label) for b in stack.images[position].boxes]


def test_a_labelled_class_is_looked_harder_for(stack: Stack) -> None:
    stack.context.settings.clue_share = 0.7
    label(stack, 0, "Dog", "indoor")
    stack.run()
    # The dog (0.4) is under its threshold (0.5), but over 0.7 of that.
    assert suggested(stack, 0) == [("cat", False), ("dog", True)]
    assert suggested(stack, 1) == [("cat", False)]


def test_a_label_the_model_sees_nothing_of_is_left_alone(stack: Stack) -> None:
    stack.context.settings.clue_share = 0.9
    label(stack, 0, "dog")
    stack.run()
    assert suggested(stack, 0) == [("cat", False)]


def test_labels_change_nothing_unless_switched_on(stack: Stack) -> None:
    label(stack, 0, "dog")
    stack.run()
    assert suggested(stack, 0) == [("cat", False)]
    assert stack.images[0].suggested_by == stack.images[1].suggested_by


def test_what_is_not_there_is_not_suggested(stack: Stack) -> None:
    label(stack, 0, "cat", absent=["cat"])
    stack.run()
    assert suggested(stack, 0) == [] and suggested(stack, 1) == [("cat", False)]


def test_new_labels_make_a_photo_due_again(stack: Stack) -> None:
    stack.context.settings.clue_share = 0.7
    stack.run()
    label(stack, 3, "dog")
    assert stack.run()["searched"] == 1
    label(stack, 3, "dog", absent=["cat"])
    assert stack.run()["searched"] == 1 and suggested(stack, 3) == [("dog", True)]
    assert stack.run()["searched"] == 0


def test_finished_photos_are_looked_at_for_labels_without_a_box(stack: Stack) -> None:
    mine = Box(class_name="dog", x=50, y=0, width=20, height=20)
    label(stack, 0, "cat", done=True, boxes=[mine])
    label(stack, 1, "cat", done=True, absent=["cat"])
    label(stack, 2, "dog", done=True, boxes=[mine])

    first = stack.run()

    assert (first["checked"], first["findings"]) == (1, 1)
    [found] = stack.images[0].findings
    assert (found.kind, found.class_name) == ("missing", "cat")
    assert stack.images[0].boxes == [mine]
    assert stack.run()["checked"] == 0

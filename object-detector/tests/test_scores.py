import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
from src.ml import jobs
from src.ml.merge import Candidate, confidence
from src.models import Box, ImageRecord, Project, SuggestParams

BOX = {"class_name": "cat", "x": 1, "y": 2, "width": 30, "height": 20}


def candidate(score: float, name: str = "cat", x: float = 0) -> Candidate:
    return Candidate(class_name=name, score=score, x1=x, y1=0, x2=x + 10, y2=10)


def test_confidence_is_the_surest_prediction_of_that_class_in_that_place() -> None:
    predictions = [candidate(0.4), candidate(0.7, x=1), candidate(0.9, "dog"), candidate(1, x=8)]

    assert confidence(candidate(0), predictions) == 0.7
    assert confidence(candidate(0, "fox"), predictions) == 0


def test_a_score_stays_with_an_unchanged_box_until_it_is_reviewed(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    # A person can't give a box a score.
    saved = client.put(
        f"{url}/images/0", json={"boxes": [{**BOX, "score": 1}], "done": True}
    ).json()
    assert saved["boxes"][0]["score"] is None

    client.put(f"{url}/images/0/scores", json={"boxes": [{**BOX, "score": 0.2}]})
    assert client.get(url).json()["to_review"] == 1
    assert client.get(f"{url}/next-unsure").json() == {"position": 0}
    kept = client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True}).json()
    assert kept["boxes"][0]["score"] == 0.2

    client.post(f"{url}/images/0/reviewed", json=BOX)
    assert client.get(url).json()["to_review"] == 0
    assert client.get(f"{url}/next-unsure").json() == {"position": None}

    moved = client.put(f"{url}/images/0", json={"boxes": [{**BOX, "x": 20}], "done": True}).json()
    assert (moved["boxes"][0]["score"], moved["boxes"][0]["reviewed"]) == (None, False)


def test_suggesting_with_a_champion_also_scores_labelled_photos(monkeypatch, tmp_path) -> None:
    sure = Box(class_name="cat", x=1, y=2, width=30, height=20, suggested=True)

    class Registry:
        def __init__(self, uri: str) -> None: ...

        def champion(self, project_id: int):
            return SimpleNamespace(version="1")

        def fetch(self, champion, folder):
            return SimpleNamespace(checkpoint=folder, classes=["cat"], thresholds={"cat": 0.7})

    class Detector:
        classes = ["cat"]

        def __init__(self, *args) -> None: ...

        def find(self, path, threshold):
            return [(sure, 0.8)]

    monkeypatch.setitem(sys.modules, "src.ml.registry", SimpleNamespace(Registry=Registry))
    monkeypatch.setitem(sys.modules, "src.ml.detector", SimpleNamespace(Detector=Detector))
    monkeypatch.setattr(jobs.folders, "image_path", lambda root, path: path)
    labelled = Box(class_name="cat", x=1, y=2, width=30, height=20)
    images = [
        ImageRecord(id=1, position=0, path="a.jpg", done=True, boxes=[labelled]),
        ImageRecord(id=2, position=1, path="b.jpg", done=False, boxes=[]),
    ]
    sent = {}
    api = SimpleNamespace(
        project=lambda _: Project(id=1, name="p", folder="f", classes=["cat"], images=2, done=1),
        images=lambda _: images,
        suggest=lambda _, position, boxes, by: sent.update({"suggested": boxes}) or True,
        score=lambda _, position, boxes: sent.update({"scored": boxes}),
        find=lambda _, position, findings, by: sent.update({"found": findings}),
    )
    context = SimpleNamespace(
        api=api,
        root=None,
        gpu=SimpleNamespace(acquire=lambda _: None),
        settings=SimpleNamespace(
            tracking_uri="", data_dir=tmp_path, infer_free_mib=0, clue_share=1
        ),
        say=lambda *_: None,
    )

    result = jobs.suggest(context, SuggestParams(project_id=1))

    assert result["checked"] == 1
    assert [b.score for b in sent["suggested"]] == [0.8]
    assert [(b.score, b.suggested) for b in sent["scored"]] == [(0.8, False)]
    assert sent["found"] == []


def test_accepting_a_weak_suggestion_counts_as_reviewing_it(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    client.put(f"{url}/images/0/suggestions", json={"boxes": [{**BOX, "score": 0.4}]})
    assert client.get(url).json()["to_review"] == 0

    saved = client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True}).json()

    assert (saved["boxes"][0]["score"], saved["boxes"][0]["reviewed"]) == (0.4, True)
    assert client.get(url).json()["to_review"] == 0

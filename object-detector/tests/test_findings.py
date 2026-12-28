import pytest
from fastapi.testclient import TestClient
from src.ml.doubts import doubts
from src.models import Box, Finding, FindingKind


def box(name: str, x: float, width: float = 20) -> Box:
    return Box(class_name=name, x=x, y=0, width=width, height=20)


SURE = {"cat": 0.4, "dog": 0.7}


def found(labelled: list[Box], *predicted: tuple[Box, float]) -> list[tuple[FindingKind, str]]:
    return [(f.kind, f.class_name) for f in doubts(labelled, list(predicted), SURE)]


def test_what_has_no_box_and_what_has_the_wrong_one() -> None:
    assert found([], (box("cat", 0), 0.9)) == [(FindingKind.MISSING, "cat")]
    assert found([box("dog", 1)], (box("cat", 0), 0.9)) == [(FindingKind.WRONG_CLASS, "cat")]
    assert found([box("cat", 1)], (box("cat", 0), 0.9)) == []


def test_a_doubtful_model_says_nothing() -> None:
    # The dog is under its own threshold, the cat over its own but not sure.
    assert found([], (box("dog", 0), 0.65), (box("cat", 40), 0.45)) == []


def test_a_loose_box_is_not_a_missing_one() -> None:
    assert found([box("cat", 0, width=50)], (box("cat", 0), 0.9)) == []


def test_one_place_is_doubted_once_and_not_where_the_model_agrees() -> None:
    assert found([], (box("cat", 0), 0.8), (box("dog", 1), 0.9)) == [(FindingKind.MISSING, "dog")]
    # It would call it a cat as well, but it does see the dog.
    assert found([box("dog", 0)], (box("cat", 0), 0.9), (box("dog", 0), 0.8)) == []


@pytest.fixture
def url(client: TestClient) -> str:
    body = {"name": "p", "folder": "pets", "classes": ["cat", "dog"]}
    made = client.post("/api/projects", json=body).json()
    url = f"/api/projects/{made['id']}"
    client.put(f"{url}/images/0", json={"boxes": [box("dog", 0).model_dump()], "done": True})
    return url


def put(client: TestClient, url: str, *findings: Finding) -> list[dict]:
    body = {"findings": [f.model_dump(mode="json") for f in findings]}
    return client.put(f"{url}/images/0/findings", json=body).json()["findings"]


def finding(kind: FindingKind, name: str, x: float) -> Finding:
    return Finding(kind=kind, class_name=name, x=x, y=0, width=20, height=20, score=0.9)


MISSING = finding(FindingKind.MISSING, "cat", 60)
WRONG = finding(FindingKind.WRONG_CLASS, "cat", 0)


def test_findings_are_reviewed_and_stay_dismissed(client: TestClient, url: str) -> None:
    kept = put(client, url, MISSING, WRONG)

    assert len(kept) == 2
    assert client.get(url).json()["to_review"] == 2
    assert client.get(f"{url}/next-unsure").json() == {"position": 0}

    for one in kept:
        client.post(f"{url}/images/0/findings/{one['id']}/dismissed", json={})
    # The next check finds the first again, a pixel off.
    assert put(client, url, MISSING.model_copy(update={"x": 61})) == []
    assert client.get(url).json()["to_review"] == 0
    assert client.get(f"{url}/next-unsure").json() == {"position": None}
    assert client.post(f"{url}/images/0/findings/999/dismissed", json={}).status_code == 404


def test_correcting_the_labels_settles_them(client: TestClient, url: str) -> None:
    put(client, url, MISSING, WRONG)

    def save(*boxes: Box) -> list[str]:
        body = {"boxes": [b.model_dump() for b in boxes], "done": True}
        return [f["kind"] for f in client.put(f"{url}/images/0", json=body).json()["findings"]]

    assert save(box("dog", 0), box("dog", 50)) == ["missing", "wrong_class"]
    assert save(box("dog", 0), box("cat", 60)) == ["wrong_class"]
    assert save(box("cat", 0), box("cat", 60)) == []


def test_a_photo_relabelled_meanwhile_is_not_doubted(client: TestClient, url: str) -> None:
    boxes = [box("cat", 0).model_dump(), box("cat", 60).model_dump()]
    client.put(f"{url}/images/0", json={"boxes": boxes, "done": True})
    assert put(client, url, MISSING, WRONG) == []

    client.put(f"{url}/images/0", json={"boxes": [], "done": False})
    assert put(client, url, MISSING) == []


def test_deleting_the_project_takes_its_findings_along(client: TestClient, url: str) -> None:
    put(client, url, MISSING)

    assert client.delete(url).status_code == 204

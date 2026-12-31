"""Image-level labels as clues to what is on a photo."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from src.clues import Matcher
from src.models import ClassHint

BOX = {"class_name": "cat", "x": 1, "y": 1, "width": 10, "height": 10}


@pytest.mark.parametrize(
    "label, expected",
    [
        ("Great White", "great-white"),
        ("great_white", "great-white"),
        ("GREATWHITE", "great-white"),
        ("Carcharodon", "great-white"),
        ("tiger shark", "tiger"),
        ("shark", None),
        ("--", None),
    ],
)
def test_which_class_a_label_means(label: str, expected: str | None) -> None:
    hints = {
        "great-white": ClassHint(aliases=["carcharodon", "tiger"]),
        "tiger": ClassHint(aliases=["Tiger_Shark"]),
    }
    matcher = Matcher(["great-white", "tiger"], hints)
    assert matcher.class_of(label) == expected
    assert matcher.class_of("tiger") == "tiger"  # its own name, not the other's alias


def test_labels_for_one_class_are_one_clue() -> None:
    matcher = Matcher(["cat"], {"cat": ClassHint(aliases=["kitty"])})
    named, other = matcher.clues({"Cat": [""], "kitty": ["tagger"], "indoor": [""]})
    assert (named.class_name, named.labels, named.sources) == (
        "cat",
        ["Cat", "kitty"],
        ["", "tagger"],
    )
    assert (other.class_name, other.labels) == (None, ["indoor"])


@pytest.fixture
def url(client: TestClient) -> str:
    """Photos 0 (labelled cat, indoor), 1 (dog, by the tagger) and 2 (nothing)."""
    body = {"name": "p", "folder": "pets", "classes": ["cat", "dog"]}
    return f"/api/projects/{client.post('/api/projects', json=body).json()['id']}"


def missing(client: TestClient, url: str) -> int:
    return client.get(f"{url}/missing").json()["photos"]


def clues(client: TestClient, url: str, position: int) -> list:
    return [
        (c["class_name"], c["labels"])
        for c in client.get(f"{url}/images/{position}").json()["clues"]
    ]


def say(client: TestClient, url: str, position: int, **what: list[str]) -> dict:
    body = {"absent": [], "added": [], **what}
    response = client.put(f"{url}/images/{position}/clues", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_label_is_settled_by_a_box_or_a_person(client: TestClient, url: str) -> None:
    assert clues(client, url, 0) == [("cat", ["general:cat"]), (None, ["indoor"])]
    assert missing(client, url) == 2
    suggested = [{**BOX, "suggested": True}]
    client.put(f"{url}/images/0", json={"boxes": suggested, "done": False})
    assert missing(client, url) == 2

    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": False})
    assert missing(client, url) == 1
    assert say(client, url, 1, absent=["dog"])["absent"] == ["dog"]
    assert missing(client, url) == 0
    say(client, url, 1)
    assert missing(client, url) == 1


def test_confirming_leaves_a_missing_label_to_settle_later(client: TestClient, url: str) -> None:
    client.put(f"{url}/images/0", json={"boxes": [], "done": True})
    assert missing(client, url) == 2


def test_boxing_what_was_said_not_to_be_there(client: TestClient, url: str) -> None:
    say(client, url, 0, absent=["cat", "dog"])
    saved = client.put(f"{url}/images/0", json={"boxes": [BOX], "done": False}).json()
    assert saved["absent"] == ["dog"]


def test_a_label_a_person_adds_stays_after_refreshing(client: TestClient, url: str) -> None:
    say(client, url, 2, added=["dog"])
    say(client, url, 0, added=["cat"])  # which its file says as well
    assert clues(client, url, 2) == [("dog", ["dog"])] and missing(client, url) == 3
    client.post(f"{url}/refresh", json={})
    assert clues(client, url, 2) == [("dog", ["dog"])]
    by_label = {"kind": "label", "labels": ["dog"], "sources": ["added here"]}
    assert client.put(f"{url}/mode", json=by_label).json()["mode_images"] == 1

    say(client, url, 2)
    assert clues(client, url, 2) == []
    assert client.get(f"{url}/images/0").json()["labels"]["cat"] == ["added here"]
    refused = client.put(f"{url}/images/2/clues", json={"absent": [], "added": ["cow"]})
    assert refused.status_code == 422


def test_working_through_photos_missing_a_label(client: TestClient, url: str) -> None:
    now = client.put(f"{url}/mode", json={"kind": "missing"}).json()
    assert (now["mode"]["kind"], now["mode_images"]) == ("missing", 2)
    # A person's choices, and the folder's, are only looked at again on asking.
    say(client, url, 0, absent=["cat"])
    assert client.get(url).json()["mode_images"] == 2
    assert client.put(f"{url}/mode", json={"kind": "missing"}).json()["mode_images"] == 1


def test_another_name_for_a_class(client: TestClient, url: str, root: Path) -> None:
    (root / "pets/more/c.tagger.json").write_text(json.dumps(["House Cat"]))
    client.post(f"{url}/refresh", json={})
    assert clues(client, url, 2) == [(None, ["House Cat"])]
    hints = {"hints": {"cat": {"aliases": ["house_cat"]}}}
    assert client.put(f"{url}/hints", json=hints).status_code == 200
    assert clues(client, url, 2) == [("cat", ["House Cat"])] and missing(client, url) == 3

"""Labels with a category, from folder names and side files, and what a category does."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from src import coco, folders, labels, sidecars
from src.clues import Matcher
from src.models import CategoryUse, ImageRecord

PHOTOS = ("sea_life-great_white/a.jpg", "sea_life-sea_turtle/b.jpg", "2024-01-05/c.jpg", "d.jpg")


@pytest.mark.parametrize(
    "label, expected",
    [
        ("animal:great_white", ("animal", "great_white")),
        ("shark", ("", "shark")),
        ("source: https://example.com/a", ("source", "https://example.com/a")),
        ("https://example.com/a", ("", "https://example.com/a")),
        ("meta:", ("", "meta:")),
        (":x", ("", ":x")),
    ],
)
def test_a_label_splits_into_its_category_and_name(label: str, expected: tuple) -> None:
    assert labels.split(label) == expected


@pytest.mark.parametrize(
    "folder, expected",
    [
        ("sea_life-great_white", "sea_life:great_white"),
        ("images", None),
        ("2024-01-05", None),
        ("-shark", None),
        ("animal-", None),
    ],
)
def test_which_folder_names_are_labels(folder: str, expected: str | None) -> None:
    assert labels.of_folder(folder) == expected


def test_side_files_keep_their_categories(tmp_path: Path) -> None:
    path = tmp_path / "x.original.txt"
    path.write_text("animal:great_white\nmeta:underwater, source : reef_camera\nshark\n")

    assert sidecars.read_labels(path) == {
        "animal:great_white",
        "meta:underwater",
        "source:reef_camera",
        "shark",
    }


def test_meta_and_source_are_context_unless_the_project_says_otherwise() -> None:
    assert labels.use_of("Meta", {}) == labels.use_of("source", {}) == CategoryUse.CONTEXT
    assert labels.use_of("animal", {}) == labels.use_of("", {}) == CategoryUse.BOX
    assert labels.use_of("META", {"meta": CategoryUse.BOX}) == CategoryUse.BOX


def test_only_categories_to_box_are_clues() -> None:
    found = {
        "sea_life:great_white": ["folder"],
        "meta:great white": ["original"],
        "source:reef": ["original"],
        "junk:great_white": ["folder"],
    }
    matcher = Matcher(["great-white"], {}, {"junk": CategoryUse.IGNORE})

    [clue] = matcher.clues(found)

    assert (clue.class_name, clue.labels) == ("great-white", ["sea_life:great_white"])
    assert matcher.context(found) == ["meta:great white", "source:reef"]
    assert matcher.unsettled({"meta:great white": ["original"]}, [], []) == []


def test_a_bare_label_chosen_earlier_still_finds_it_with_a_category() -> None:
    scan = folders.LabelScan(
        images={"a": {"original": {"animal:cat"}}, "b": {"original": {"meta:dog"}}}, unreadable=0
    )

    assert folders.select(scan, ["cat"], []) == ["a"]
    assert folders.select(scan, ["animal:cat"], []) == ["a"]
    assert folders.select(scan, ["plant:cat"], []) == []


def test_many_values_of_one_category_leave_room_for_the_others() -> None:
    found = {"original": {f"source:{n}" for n in range(9)} | {"animal:cat"}}
    scan = folders.LabelScan(images={"a": found}, unreadable=0)

    names = [name for name, _ in folders.summarise(scan, [], limit=3).labels]

    assert "animal:cat" in names and len(names) == 4


def test_coco_entries_carry_every_label() -> None:
    image = ImageRecord(
        id=1,
        position=0,
        path="a.jpg",
        width=10,
        height=10,
        labels={"meta:underwater": ["original"], "shark": ["added here"]},
    )

    [entry] = coco.document(["shark"], [(image, "a.jpg")])["images"]

    assert entry["labels"] == [
        {"category": "meta", "label": "underwater"},
        {"category": "", "label": "shark"},
    ]


@pytest.fixture
def sea(root: Path) -> Path:
    for name in PHOTOS:
        (root / "sea" / name).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (100, 50)).save(root / "sea" / name)
    (root / "sea" / "d.original.txt").write_text("animal:shark\nmeta:underwater")
    return root / "sea"


def project(client: TestClient, **more) -> str:
    body = {"name": "s", "folder": "sea", "classes": ["great-white", "shark"], **more}
    return f"/api/projects/{client.post('/api/projects', json=body).json()['id']}"


def photo(client: TestClient, url: str, path: str) -> dict:
    listed = client.get(f"{url}/images").json()
    [at] = [i["position"] for i in listed if i["path"] == f"sea/{path}"]
    return client.get(f"{url}/images/{at}").json()


def test_a_project_reads_folder_names_and_side_files(client: TestClient, sea: Path) -> None:
    url = project(client)

    in_folder = photo(client, url, "sea_life-great_white/a.jpg")
    assert in_folder["labels"] == {"sea_life:great_white": ["folder"]}
    assert [c["class_name"] for c in in_folder["clues"]] == ["great-white"]
    assert photo(client, url, "2024-01-05/c.jpg")["labels"] == {}
    beside = photo(client, url, "d.jpg")
    assert [c["class_name"] for c in beside["clues"]] == ["shark"]
    assert beside["context"] == ["meta:underwater"]
    assert client.get(f"{url}/missing").json()["photos"] == 2


def test_changing_what_a_category_does(client: TestClient, sea: Path) -> None:
    url = project(client, categories={"sea_life": "ignore"})
    assert client.get(url).json()["categories"] == {"sea_life": "ignore"}
    assert client.get(f"{url}/missing").json()["photos"] == 1

    changed = client.put(f"{url}/categories", json={"categories": {"animal": "context"}})

    assert changed.json()["categories"] == {"animal": "context"}
    assert client.get(f"{url}/missing").json()["photos"] == 1
    assert photo(client, url, "d.jpg")["clues"] == []


def test_the_folder_says_what_each_category_does(client: TestClient, sea: Path) -> None:
    found = client.get("/api/folders/labels?path=sea").json()

    assert found["uses"] == {"animal": "box", "meta": "context", "sea_life": "box"}


def test_refreshing_gives_an_older_project_its_categories(client: TestClient, sea: Path) -> None:
    url = project(client)
    at = photo(client, url, "d.jpg")["position"]
    client.put(f"{url}/images/{at}/clues", json={"absent": [], "added": ["great-white"]})
    (sea / "d.original.txt").write_text("animal:shark\nsource:reef")

    client.post(f"{url}/refresh", json={})

    assert photo(client, url, "d.jpg")["labels"] == {
        "animal:shark": ["original"],
        "source:reef": ["original"],
        "great-white": ["added here"],
    }

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

BOX = {"class_name": "cat", "x": 1, "y": 1, "width": 10, "height": 10}


def make(client: TestClient, folder: str = "pets") -> dict:
    body = {"name": "p", "folder": folder, "classes": ["cat", "dog"]}
    response = client.post("/api/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def around(client: TestClient, url: str, position: int) -> tuple:
    found = client.get(f"{url}/images/{position}/around").json()
    return found["previous"], found["place"], found["next"]


def after(client: TestClient, url: str, position: int) -> int | None:
    return client.get(f"{url}/next-unlabelled?after={position}").json()["position"]


@pytest.fixture
def url(client: TestClient) -> str:
    """Photos 0 (labelled cat, indoor), 1 (dog, by the tagger) and 2 (nothing)."""
    return f"/api/projects/{make(client)['id']}"


@pytest.mark.parametrize("first", ["data", "data/images"])
def test_a_folder_has_one_project_however_it_is_named(
    client: TestClient, root: Path, first: str
) -> None:
    (root / "data/images/trip").mkdir(parents=True)
    for name in ("a.jpg", "trip/b.jpg"):
        Image.new("RGB", (10, 10)).save(root / "data/images" / name)
    (root / "same").symlink_to(root / "data")
    made = make(client, first)

    for folder in ("data", "data/", "data/images", "same"):
        body = {"name": "q", "folder": folder, "classes": ["a"]}
        refused = client.post("/api/projects", json=body)
        assert (refused.status_code, refused.json()["project"]) == (409, made["id"]), folder

    # A folder inside it is another one.
    assert make(client, "data/images/trip")["images"] == 1


def test_a_new_project_keeps_what_the_label_files_say(client: TestClient, url: str) -> None:
    assert client.get(f"{url}/images/0").json()["labels"] == {"general:cat": [""], "indoor": [""]}
    assert client.get(f"{url}/images/1").json()["labels"] == {"dog": ["tagger"]}
    summary = client.get(f"{url}/labels").json()
    assert (summary["with_labels"], summary["sources"]) == (2, ["", "tagger"])
    only = client.get(f"{url}/labels", params={"source": "tagger"}).json()
    assert only["labels"] == [["dog", 1]]


def test_every_photo_is_the_mode_to_start_with(client: TestClient, url: str) -> None:
    project = client.get(url).json()
    assert (project["mode"]["kind"], project["mode_images"]) == ("all", 3)
    assert [around(client, url, n) for n in range(3)] == [(None, 1, 1), (0, 2, 2), (1, 3, None)]


def test_working_by_label(client: TestClient, url: str) -> None:
    client.put(f"{url}/images/2", json={"boxes": [BOX], "done": True})
    before = client.get(f"{url}/images").json()

    by_file = {"kind": "label", "labels": ["cat"], "sources": [""]}
    assert client.put(f"{url}/mode", json=by_file).json()["mode_images"] == 1
    project = client.put(f"{url}/mode", json={"kind": "label", "labels": ["cat"]}).json()

    # The one boxed in the app is there too, unless only the files are asked.
    assert (project["mode_images"], project["mode_done"], project["images"]) == (2, 1, 3)
    assert (around(client, url, 0), around(client, url, 2)) == ((None, 1, 2), (0, 2, None))
    # One outside the mode leads to its first.
    assert around(client, url, 1) == (None, None, 0)
    assert (after(client, url, 0), after(client, url, 1)) == (0, 0)
    assert client.get(url).json()["mode"]["labels"] == ["cat"]

    # Changing how photos are gone through changes nothing on them.
    client.put(f"{url}/mode", json={"kind": "all"})
    assert client.get(f"{url}/images").json() == before


def test_working_through_what_a_search_found_best_first(client: TestClient, url: str) -> None:
    client.put(f"{url}/priorities", json={"positions": [0, 1, 2]})
    paths = ["pets/more/c.jpg", "elsewhere.jpg", "pets/a.jpg"]
    found = client.put(f"{url}/mode", json={"kind": "similar", "words": "a cat", "paths": paths})

    assert (found.json()["mode_images"], found.json()["mode"]["words"]) == (2, "a cat")
    assert (around(client, url, 2), around(client, url, 0)) == ((None, 1, 0), (2, 2, None))
    assert [after(client, url, n) for n in (-1, 2, 0)] == [2, 0, 2]


def test_reviewing_is_a_mode(client: TestClient, url: str) -> None:
    client.put(f"{url}/images/1", json={"boxes": [BOX], "done": True})
    client.put(f"{url}/images/1/scores", json={"boxes": [{**BOX, "score": 0.1}]})

    assert client.put(f"{url}/mode", json={"kind": "review"}).json()["mode_images"] == 1
    assert around(client, url, 0) == (None, None, 1)


def test_a_mode_with_no_photos_is_refused_and_the_old_one_stays(
    client: TestClient, url: str
) -> None:
    client.put(f"{url}/mode", json={"kind": "label", "labels": ["dog"]})

    for empty in (
        {"kind": "label", "labels": ["cow"]},
        {"kind": "label"},
        {"kind": "similar", "paths": ["private/deeper/x.jpg"]},
        {"kind": "review"},
    ):
        assert client.put(f"{url}/mode", json=empty).status_code == 422, empty
    project = client.get(url).json()
    assert (project["mode"]["labels"], project["mode_images"]) == (["dog"], 1)


def test_reading_the_folder_again_adds_photos_and_keeps_the_work(
    client: TestClient, url: str, root: Path
) -> None:
    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True})
    client.put(f"{url}/mode", json={"kind": "label", "labels": ["dog"]})
    Image.new("RGB", (10, 10)).save(root / "pets/0-new.jpg")
    (root / "pets/0-new.txt").write_text("dog")
    (root / "pets/a.txt").write_text("cat, dog")
    (root / "pets/more/c.jpg").unlink()

    found = client.post(f"{url}/refresh", json={}).json()

    assert (found["added"], found["missing"], found["project"]["images"]) == (1, 1, 4)
    # The new one goes last, though its name comes first, and the mode has it.
    assert client.get(f"{url}/images/3").json()["path"] == "pets/0-new.jpg"
    assert found["project"]["mode_images"] == 3
    kept = client.get(f"{url}/images/0").json()
    assert (kept["done"], len(kept["boxes"]), list(kept["labels"])) == (True, 1, ["cat", "dog"])
    assert client.post(f"{url}/refresh", json={}).json()["added"] == 0

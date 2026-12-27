from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from src.app import create_app
from src.settings import Settings

from conftest import database


def make(client: TestClient, **extra) -> dict:
    body = {"name": "pets", "folder": "pets", "classes": ["cat", "dog"], **extra}
    response = client.post("/api/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def box(**changes) -> dict:
    return {"class_name": "cat", "x": 10, "y": 5, "width": 20, "height": 10, **changes}


def test_browsing_lists_subfolders_and_counts_images(client: TestClient) -> None:
    assert client.get("/api/folders", params={"path": "pets"}).json() == {
        "path": "pets",
        "folders": ["more"],
        "images": 2,
    }


@pytest.mark.parametrize("path", ["..", "pets/../..", "/etc"])
def test_nothing_outside_the_images_folder_is_reachable(client: TestClient, path: str) -> None:
    assert client.get("/api/folders", params={"path": path}).status_code == 400


def test_a_whole_folder_includes_its_subfolders(client: TestClient) -> None:
    assert make(client)["images"] == 3


def test_labels_are_summarised_and_can_pick_the_images(client: TestClient) -> None:
    summary = client.get("/api/folders/labels", params={"path": "pets"}).json()
    project = make(client, filter={"labels": ["dog"]})

    assert summary["labels"] == [["cat", 1], ["dog", 1], ["indoor", 1]]
    assert summary["sources"] == ["", "tagger"]
    assert project["images"] == 1
    assert client.get(f"/api/projects/{project['id']}/images/0").json()["path"] == "pets/b.png"


def test_boxes_are_saved_clamped_and_exported_as_coco(client: TestClient) -> None:
    url = f"/api/projects/{make(client)['id']}"

    saved = client.put(f"{url}/images/0", json={"boxes": [box(width=500)], "done": True})
    exported = client.get(f"{url}/export").json()

    assert saved.json()["boxes"][0]["width"] == 90
    assert client.get(f"{url}/images/0").json()["done"] is True
    assert [i["file_name"] for i in exported["images"]] == ["pets/a.jpg"]
    assert (exported["images"][0]["width"], exported["images"][0]["height"]) == (100, 50)
    assert exported["annotations"][0]["bbox"] == [10, 5, 90, 10]
    assert exported["categories"] == [{"id": 1, "name": "cat"}, {"id": 2, "name": "dog"}]
    assert client.get(f"{url}/next-unlabelled", params={"after": 2}).json() == {"position": 1}


def test_an_unknown_class_is_refused_and_a_used_one_cannot_be_removed(
    client: TestClient,
) -> None:
    url = f"/api/projects/{make(client)['id']}"
    client.put(f"{url}/images/0", json={"boxes": [box()], "done": True})

    bad = client.put(f"{url}/images/0", json={"boxes": [box(class_name="cow")], "done": True})
    removed = client.put(f"{url}/classes", json={"classes": ["dog"]})

    assert (bad.status_code, removed.status_code) == (422, 409)


def test_the_image_file_is_served(client: TestClient) -> None:
    url = f"/api/projects/{make(client)['id']}/images/0/file"

    assert client.get(url).headers["content-type"] == "image/jpeg"


def test_another_sites_requests_are_refused(client: TestClient) -> None:
    form = client.post("/api/projects", content="{}", headers={"content-type": "text/plain"})
    rebound = client.get("/api/projects", headers={"host": "evil.example"})

    assert (form.status_code, rebound.status_code) == (415, 400)


@pytest.mark.parametrize("path", ["private", "Private/deeper", "pets/../PRIVATE"])
def test_an_excluded_folder_cannot_be_opened(client: TestClient, path: str) -> None:
    assert client.get("/api/folders", params={"path": path}).status_code == 400
    new = {"name": "n", "folder": path, "classes": ["a"]}
    assert client.post("/api/projects", json=new).status_code == 400


def test_an_excluded_folder_is_neither_listed_nor_walked_into(
    client: TestClient, root: Path, tmp_path: Path
) -> None:
    assert "private" not in client.get("/api/folders").json()["folders"]
    (root / "private").rename(root / "pets" / "private")
    (root / "pets" / "link").symlink_to(root / "pets" / "private")
    settings = Settings(
        images_root=root, excluded_folders="pets/private", allowed_hosts=["testserver"]
    )
    (tmp_path / "other").mkdir()
    other = TestClient(create_app(settings, database(tmp_path / "other")))
    assert other.get("/api/folders", params={"path": "pets/link"}).status_code == 400
    new = {"name": "n", "folder": "pets", "classes": ["a"]}
    assert other.post("/api/projects", json=new).json()["images"] == 3


def test_a_project_needs_a_chosen_folder(client: TestClient) -> None:
    new = {"name": "n", "folder": "", "classes": ["a"]}
    assert client.post("/api/projects", json=new).status_code == 422


def test_a_linked_label_file_cannot_reach_an_excluded_folder(
    client: TestClient, root: Path
) -> None:
    (root / "private" / "x.txt").write_text("hidden")
    (root / "pets" / "more" / "c.txt").symlink_to(root / "private" / "x.txt")
    summary = client.get("/api/folders/labels", params={"path": "pets"}).json()
    assert summary["unreadable"] == 1
    assert "hidden" not in [label for label, _ in summary["labels"]]

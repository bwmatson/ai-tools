"""Drafts, confirming, and the files boxes are saved in, as the worker writes them."""

import json
from pathlib import Path

import pytest
from PIL import Image
from src.annotation_files import place_of

BOX = {"class_name": "cat", "x": 10, "y": 5, "width": 20, "height": 10}
YOLO = "0 0.200000 0.200000 0.200000 0.200000\n"


@pytest.mark.parametrize(
    "folder, paths, expected",
    [
        ("s", ["s/a.jpg", "s/trip/b.jpg"], ("s", "s")),
        ("s", ["s/images/a.jpg", "s/images/trip/b.jpg"], ("s", "s/images")),
        ("s", ["s/images/a.jpg", "s/b.jpg"], ("s", "s")),
        ("s", ["s/images/a.jpg", "s/more/b.jpg"], ("s", "s")),
        ("s/images", ["s/images/a.jpg"], ("s", "s/images")),
        ("s", ["s/images.jpg"], ("s", "s")),
    ],
)
def test_where_the_files_go(folder: str, paths: list[str], expected: tuple) -> None:
    place = place_of(folder, paths)
    assert (place.base, place.photos) == expected


def test_a_draft_becomes_confirmed_files(work) -> None:
    before = (work.photos / "a.txt").read_bytes()
    work.start()

    draft = work.save(1, BOX, done=False)
    assert (draft["draft"], draft["done"]) == (True, False)
    assert work.client.get("/api/jobs/due").json() == {"due": 1}
    assert work.write()
    files = work.files()
    assert files["labels_draft/trip/b.txt"] == YOLO
    assert "labels/trip/b.txt" not in files and "annotations/confirmed.json" not in files
    assert work.coco("draft") == {"trip/b.jpg": [("cat", [10, 5, 20, 10])]}

    confirmed = work.save(1, BOX)
    assert (confirmed["draft"], confirmed["done"]) == (False, True)
    work.write()
    files = work.files()
    assert files["labels/trip/b.txt"] == YOLO
    assert not any("draft" in name for name in files)
    assert not (work.base / "labels_draft").exists()
    assert work.coco() == {"trip/b.jpg": [("cat", [10, 5, 20, 10])]}
    assert 'names:\n  0: "cat"\n  1: "dog"\n' in files["data.yaml"]

    now = work.image(1)
    assert now["written"] == now["revision"] and now["write_error"] is None
    assert not work.write() and work.client.get("/api/jobs/due").json() == {"due": 0}
    assert (work.photos / "a.txt").read_bytes() == before


def test_editing_a_confirmed_photo_leaves_its_file_until_confirmed_again(work) -> None:
    work.start()
    work.save(0, BOX)
    work.write()

    # Taking everything off is a change to confirm too.
    assert work.save(0, done=False)["draft"] is True
    work.write()
    assert work.files()["labels/a.txt"] == YOLO and work.files()["labels_draft/a.txt"] == ""
    assert work.coco() == {"a.jpg": [("cat", [10, 5, 20, 10])]}
    assert work.coco("draft") == {"a.jpg": []}

    work.save(0)  # no objects here
    work.write()
    assert work.files()["labels/a.txt"] == "" and "labels_draft/a.txt" not in work.files()
    assert work.coco() == {"a.jpg": []}


def test_a_draft_taken_back_leaves_no_file(work) -> None:
    work.start()
    work.save(0, BOX, done=False)
    work.write()
    assert work.save(0, done=False)["draft"] is False
    work.write()
    assert not any("draft" in name for name in work.files())


def test_suggestions_are_not_written_or_confirmed(work) -> None:
    work.start()
    suggested = {**BOX, "x": 50, "suggested": True}
    kept = work.save(0, BOX, suggested)
    assert (kept["done"], kept["draft"]) == (False, True)
    work.write()
    assert work.coco("draft") == {"a.jpg": [("cat", [10, 5, 20, 10])]}
    url = f"{work.url}/images/0/suggestions"
    assert work.client.put(url, json={"boxes": [], "by": "m"}).status_code == 409


def test_other_photos_and_what_other_tools_added_stay(work) -> None:
    work.start()
    work.save(0, BOX)
    work.write()
    path = work.base / "annotations/confirmed.json"
    document = json.loads(path.read_text())
    document["images"].append({"id": 70, "file_name": "theirs.jpg", "width": 1, "height": 1})
    document["images"][0]["licence"] = 3
    document["annotations"].append({"id": 90, "image_id": 70, "category_id": 1, "bbox": [0] * 4})
    path.write_text(json.dumps(document))

    work.save(1, {**BOX, "class_name": "dog"})
    work.write()

    after = json.loads(path.read_text())
    assert after["images"][0]["licence"] == 3
    assert set(work.coco()) == {"a.jpg", "theirs.jpg", "trip/b.jpg"}
    assert work.coco()["trip/b.jpg"] == [("dog", [10, 5, 20, 10])]
    assert len({a["id"] for a in after["annotations"]}) == 3


def test_an_unreadable_file_is_left_alone_and_tried_again_later(work) -> None:
    work.start(yolo=False)
    work.save(0, BOX)
    work.write()
    path = work.base / "annotations/confirmed.json"
    path.write_text("{ not json")

    work.save(1, BOX)
    assert work.write()
    assert path.read_text() == "{ not json"
    now = work.image(1)
    assert now["written"] < now["revision"] and "not readable JSON" in now["write_error"]
    assert not work.write()  # not every few seconds
    path.unlink()
    work.save(1, BOX)
    work.write()
    assert work.image(1)["write_error"] is None and "trip/b.jpg" in work.coco()


def test_an_older_write_does_not_hide_newer_work(work) -> None:
    work.start()
    first = work.save(0, BOX)
    work.save(0, {**BOX, "x": 30})
    report = {"image_id": first["id"], "revision": first["revision"], "written": True}
    assert work.client.put("/api/files/behind", json=[report]).status_code == 200
    assert work.write()
    assert work.coco() == {"a.jpg": [("cat", [30, 5, 20, 10])]}


@pytest.mark.parametrize(
    "name, format",
    [
        ("labels/other.txt", "yolo"),
        ("labels_draft/x.txt", "yolo"),
        ("data.yaml", "yolo"),
        ("annotations/confirmed.json", "coco"),
    ],
)
def test_files_the_app_did_not_make_are_never_replaced(work, name: str, format: str) -> None:
    (work.base / name).parent.mkdir(exist_ok=True)
    (work.base / name).write_text("mine")
    body = {"name": "p", "folder": "set", "classes": ["cat"]}

    refused = work.client.post("/api/projects", json=body)
    assert refused.status_code == 409 and format.upper() in refused.json()["detail"]
    assert work.client.get("/api/projects").json() == []
    place = work.client.get("/api/folders/place?path=set").json()
    assert place["base"] == "set" and place["in_the_way"][format]

    work.start(**{format: False})
    refused = work.client.put(f"{work.url}/save-to", json={"coco": True, "yolo": True})
    assert refused.status_code == 409
    work.save(0, BOX)
    work.write()
    assert (work.base / name).read_text() == "mine"


def test_nothing_is_written_through_a_link(work, tmp_path: Path) -> None:
    work.start(coco=False)
    outside = tmp_path / "outside"
    outside.mkdir()
    (work.base / "labels").symlink_to(outside)
    work.save(0, BOX)
    work.write()
    assert list(outside.iterdir()) == [] and "link" in work.image(0)["write_error"]


def test_two_photos_yolo_would_give_one_file(work) -> None:
    Image.new("RGB", (100, 50)).save(work.photos / "a.png")
    work.start()
    work.save(0, BOX)
    work.write()
    assert "a.png" in work.image(0)["write_error"]
    assert "labels/a.txt" not in work.files() and work.coco() == {
        "a.jpg": [("cat", [10, 5, 20, 10])]
    }


@pytest.mark.parametrize("work", ["images"], indirect=True)
def test_a_photo_added_outside_the_images_folder(work) -> None:
    work.start()
    Image.new("RGB", (100, 50)).save(work.base / "new.jpg")
    assert work.client.post(f"{work.url}/refresh", json={}).json()["added"] == 1
    work.save(3, BOX)
    work.save(0, BOX)
    assert work.write() and not work.write()
    assert "outside" in work.image(3)["write_error"]
    assert list(work.coco()) == ["a.jpg"]


def test_ticking_a_format_later_writes_what_is_done(work) -> None:
    work.start(coco=False, yolo=False)
    work.save(0, BOX)
    work.save(1, BOX, done=False)
    assert not work.write() and list(work.files()) == [
        (work.photos / "a.txt").relative_to(work.base).as_posix()
    ]

    now = work.client.put(
        f"{work.url}/save-to", json={"db": True, "coco": False, "yolo": True}
    ).json()["project"]
    assert now["saving"]["to"] == {"db": True, "coco": False, "yolo": True}
    work.write()
    assert {"labels/a.txt", "labels_draft/trip/b.txt"} <= set(work.files())
    assert not (work.base / "annotations").exists()

    # Unticking leaves the files; ticking again may use them.
    for yolo in (False, True):
        body = {"db": True, "coco": False, "yolo": yolo}
        assert work.client.put(f"{work.url}/save-to", json=body).status_code == 200
        assert "labels/a.txt" in work.files()


def test_removing_a_class_keeps_the_numbers_in_files_already_written(work) -> None:
    work.start()
    work.save(0, {**BOX, "class_name": "dog"})
    work.write()
    changed = work.client.put(f"{work.url}/classes", json={"classes": ["dog", "bird"]})
    assert changed.json()["saving"]["names"] == ["cat", "dog", "bird"]
    work.save(1, {**BOX, "class_name": "bird"})
    work.write()
    files = work.files()
    assert files["labels/a.txt"].startswith("1 ") and files["labels/trip/b.txt"].startswith("2 ")
    assert '2: "bird"' in files["data.yaml"]


def test_projects_sharing_a_folder_cannot_both_save_to_it(
    work, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src import folders

    work.start(coco=False, yolo=False)
    with monkeypatch.context() as patch:  # as projects made before this was refused
        patch.setattr(folders, "same_dataset", lambda *_: False)
        work.start(coco=False, yolo=False)
    refused = work.client.put(f"{work.url}/save-to", json={"coco": True, "yolo": False})
    assert refused.status_code == 409 and "same folder" in refused.json()["detail"]

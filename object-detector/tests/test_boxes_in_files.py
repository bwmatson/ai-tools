"""A project whose database is off: confirmed boxes are only in its files."""

import json
from pathlib import Path

import pytest
from src.annotation_reader import same_boxes
from src.models import Box, ImageRecord

BOX = {"class_name": "cat", "x": 10, "y": 5, "width": 20, "height": 10}
DOG = {"class_name": "dog", "x": 33.3, "y": 7.7, "width": 12.6, "height": 9.1}
FORMATS = pytest.mark.parametrize("format", ["coco", "yolo"])


def only(format: str) -> dict:
    return {"db": False, "coco": format == "coco", "yolo": format == "yolo"}


def places(image: dict) -> list[dict]:
    return [{k: b[k] for k in BOX} for b in image["boxes"]]


def project(work) -> dict:
    return work.client.get(work.url).json()


def save_to(work, **to: bool) -> dict:
    changed = work.client.put(f"{work.url}/save-to", json=to)
    assert changed.status_code == 200, changed.text
    return changed.json()


def file_of(work, format: str) -> Path:
    return work.base / ("annotations/confirmed.json" if format == "coco" else "labels/a.txt")


def break_file(work, format: str) -> None:
    file_of(work, format).rename(work.base / "moved")


def mend_file(work, format: str) -> None:
    (work.base / "moved").rename(file_of(work, format))


def test_new_projects_keep_boxes_in_both_files_and_not_the_database(work) -> None:
    body = {"name": "p", "folder": "set", "classes": ["cat"]}
    made = work.client.post("/api/projects", json=body).json()
    assert made["saving"]["to"] == {"db": False, "coco": True, "yolo": True}


def test_boxes_have_to_be_saved_somewhere(work) -> None:
    work.start()
    nowhere = {"db": False, "coco": False, "yolo": False}
    assert work.client.put(f"{work.url}/save-to", json=nowhere).status_code == 422


@FORMATS
def test_a_confirmed_photo_is_read_from_its_file(work, format: str) -> None:
    work.start(**only(format))
    work.save(0, BOX, DOG)
    assert work.image(0)["kept_in"] is None  # not before the file is there
    work.write()

    now = work.image(0)
    assert now["kept_in"] == format and now["done"] and now["read_error"] is None
    kept = ImageRecord.model_validate(now)
    assert same_boxes(kept.boxes, [Box(**BOX), Box(**DOG)], kept)
    assert places(now)[0] == BOX
    counted = project(work)
    assert (counted["class_boxes"], counted["in_files"]) == ({"cat": 1, "dog": 1}, 1)
    assert not work.write()
    # What needs to know the classes without reading files does.
    in_use = work.client.put(f"{work.url}/classes", json={"classes": ["cat"]})
    assert in_use.status_code == 409 and "dog" in in_use.json()["detail"]
    labels = work.client.get(f"{work.url}/labels").json()["labels"]
    assert ["dog", 1] in labels
    assert len(work.client.get(f"{work.url}/export").json()["annotations"]) == 2


@FORMATS
def test_drafts_stay_in_the_database_and_editing_brings_boxes_back(work, format: str) -> None:
    work.start(**only(format))
    work.save(0, BOX)
    work.save(1, BOX, done=False)
    work.write()
    assert work.image(1)["kept_in"] is None and places(work.image(1)) == [BOX]

    edited = work.save(0, BOX, DOG, done=False)
    assert (edited["kept_in"], edited["draft"], len(edited["boxes"])) == (None, True, 2)
    work.write()
    assert work.image(0)["draft"] and project(work)["class_boxes"] == {}


@FORMATS
def test_no_objects_is_not_the_same_as_no_file(work, format: str) -> None:
    work.start(**only(format))
    work.save(0)
    work.write()
    assert (work.image(0)["kept_in"], work.image(0)["read_error"]) == (format, None)

    break_file(work, format)
    now = work.image(0)
    assert now["boxes"] == [] and "missing" in now["read_error"]
    # Nor may it be changed, exported or taken for a photo without objects.
    refused = work.client.put(f"{work.url}/images/0", json={"boxes": [BOX], "done": True})
    assert refused.status_code == 409
    exported = work.client.get(f"{work.url}/export").json()
    assert exported["images"] == [] and "missing" in exported["info"]["left_out"][0]
    assert work.client.get(f"{work.url}/dataset?format=coco").status_code == 422
    [listed] = [i for i in work.client.get(f"{work.url}/images").json() if i["done"]]
    assert ImageRecord.model_validate(listed).usable is False

    mend_file(work, format)
    assert work.image(0)["read_error"] is None


def test_an_unreadable_photo_can_be_labelled_again(work) -> None:
    work.start(**only("coco"))
    work.save(0, BOX)
    work.write()
    assert work.client.post(f"{work.url}/images/0/again", json={}).status_code == 409
    break_file(work, "coco")
    now = work.client.post(f"{work.url}/images/0/again", json={}).json()
    assert (now["done"], now["draft"], now["read_error"]) == (False, False, None)
    work.save(0, DOG)
    work.write()
    assert places(work.image(0)) == [DOG]


def test_boxes_stay_in_the_database_when_the_file_has_others(work, monkeypatch) -> None:
    from src import annotation_files

    work.start(**only("coco"))
    work.save(0, BOX)
    write = annotation_files.write

    def spoiled(root, items):
        done = write(root, items)
        path = file_of(work, "coco")
        path.write_text(path.read_text().replace("20", "21"))
        return done

    monkeypatch.setattr(annotation_files, "write", spoiled)
    work.write()
    now = work.image(0)
    assert now["kept_in"] is None and places(now) == [BOX]
    assert "stay in the database" in now["write_error"] and now["written"] < now["revision"]


def test_a_late_report_does_not_drop_newer_boxes(work) -> None:
    work.start(**only("coco"))
    first = work.save(0, BOX)
    work.write()
    work.save(0, DOG)
    report = {"image_id": first["id"], "revision": first["revision"], "written": True}
    work.client.put("/api/files/behind", json=[report])
    now = work.image(0)
    assert now["kept_in"] is None and places(now) == [DOG]


@FORMATS
def test_turning_the_database_on_reads_the_files_into_it(work, format: str) -> None:
    work.start(**only(format))
    work.save(0, BOX)
    work.save(1, BOX)
    work.save(2, DOG, done=False)
    work.write()
    # Another tool moves a box meanwhile.
    path = file_of(work, format)
    if format == "coco":
        document = json.loads(path.read_text())
        document["annotations"][0]["bbox"] = [40, 5, 20, 10]
        path.write_text(json.dumps(document))
    else:
        path.write_text("0 0.5 0.2 0.2 0.2\n")

    done = save_to(work, **{**only(format), "db": True})

    assert (done["created"], done["updated"], done["unread"]) == (2, 0, [])
    path.unlink()  # so it can only be the database
    assert places(work.image(0)) == [{**BOX, "x": 40}] and work.image(0)["kept_in"] is None
    assert places(work.image(1)) == [BOX]
    assert work.image(2)["draft"] and places(work.image(2)) == [DOG]
    assert done["project"]["in_files"] == 0


def test_records_the_database_still_has_are_updated_to_the_file(work, monkeypatch) -> None:
    from src.routes import saved_files

    work.start(db=True, yolo=False)
    work.save(0, BOX)
    work.write()
    save_to(work, db=False, coco=True, yolo=False)  # nothing written again yet
    path = file_of(work, "coco")
    path.write_text(path.read_text().replace("[10.0, 5.0", "[11.0, 5.0"))
    # Its rewrite is waiting, so the database's is the newer one.
    assert save_to(work, db=True, coco=True, yolo=False)["updated"] == 0
    assert places(work.image(0)) == [BOX]

    monkeypatch.setattr(saved_files, "same_boxes", lambda *_: False)
    save_to(work, db=False, coco=True, yolo=False)
    work.client.put(
        "/api/files/behind",
        json=[
            {"image_id": i["id"], "revision": i["revision"], "written": True, "error": "x"}
            for i in [work.image(0)]
        ],
    )
    monkeypatch.undo()
    assert save_to(work, db=True, coco=True, yolo=False)["updated"] == 1
    assert places(work.image(0)) == [{**BOX, "x": 11}]


@FORMATS
def test_what_cannot_be_read_stays_and_can_be_tried_again(work, format: str) -> None:
    work.start(**only(format))
    work.save(0, BOX)
    work.write()
    break_file(work, format)

    done = save_to(work, **{**only(format), "db": True})
    assert done["created"] == 0 and [u["path"] for u in done["unread"]] == [work.image(0)["path"]]
    assert "missing" in work.image(0)["read_error"] and done["project"]["in_files"] == 1
    # The rewrite after that must not make an empty file of it.
    work.write()
    assert not file_of(work, format).exists()

    mend_file(work, format)
    again = work.client.post(f"{work.url}/sync", json={}).json()
    assert (again["created"], again["project"]["in_files"]) == (1, 0)
    assert places(work.image(0)) == [BOX]


def test_a_class_the_project_lacks_is_named(work) -> None:
    work.start(**only("coco"))
    work.save(0, BOX)
    work.write()
    path = file_of(work, "coco")
    path.write_text(path.read_text().replace('"cat"', '"lynx"'))
    done = save_to(work, db=True, coco=True, yolo=False)
    assert done["classes"] == ["lynx"] and "lynx" in done["unread"][0]["error"]
    work.client.put(f"{work.url}/classes", json={"classes": ["cat", "dog", "lynx"]})
    assert work.client.post(f"{work.url}/sync", json={}).json()["created"] == 1


def test_changing_format_moves_the_boxes_to_it(work) -> None:
    work.start(**only("coco"))
    work.save(0, BOX)
    work.write()
    save_to(work, **only("yolo"))
    assert places(work.image(0)) == [BOX]  # still read from COCO
    work.write()
    assert work.image(0)["kept_in"] == "yolo"
    file_of(work, "coco").unlink()
    assert places(work.image(0)) == [BOX]


def test_a_project_already_labelled_can_turn_its_database_off(work) -> None:
    work.start(coco=False, yolo=False)
    work.save(0, BOX)
    assert save_to(work, **only("coco"))["project"]["in_files"] == 0
    work.write()
    assert work.image(0)["kept_in"] == "coco" and places(work.image(0)) == [BOX]


@pytest.mark.parametrize(
    "line", ["7 0.5 0.5 0.1 0.1", "0 0.5 0.5 0.1", "0 0.5 0.5 0 0.1", "x 1 1 1 1", "0 nan 0 1 1"]
)
def test_a_line_that_is_no_box_is_an_error(work, line: str) -> None:
    work.start(**only("yolo"))
    work.save(0, BOX)
    work.write()
    file_of(work, "yolo").write_text(line)
    assert work.image(0)["read_error"] and work.image(0)["boxes"] == []


def test_example_boxes_come_from_files_too(work) -> None:
    work.start(**only("coco"))
    work.save(0, BOX)
    work.write()
    path = work.image(0)["path"]
    params = {"folder": "set", "examples": [path], "classes": ["cat"]}
    job = work.client.post("/api/jobs", json={"kind": "similar", "params": params}).json()
    assert job["params"]["example_boxes"] == {path: [[10, 5, 20, 10]]}

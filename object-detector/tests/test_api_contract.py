"""The app's surface: routes, what they refuse, and the order its guards run in."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from src import exporting, folders, tighten
from src.app import create_app
from src.models import Box
from src.settings import Settings

from conftest import database

BOX = {"class_name": "cat", "x": 10, "y": 5, "width": 20, "height": 10}

# (method, path): (operation, success status, response model, parameters)
ROUTES = {
    ("GET", "/health"): ("health_health_get", 200, "object", []),
    ("GET", "/api/folders"): ("browse", 200, "Listing", ["path"]),
    ("GET", "/api/folders/labels"): ("labels", 200, "LabelSummary", ["path", "source"]),
    ("GET", "/api/folders/classes"): ("folder_classes", 200, "list[array]", ["path"]),
    ("GET", "/api/folders/images"): (
        "folder_images",
        200,
        "list[string]",
        ["path", "label", "limit"],
    ),
    ("GET", "/api/thumbnail"): ("thumbnail", 200, None, ["path"]),
    ("GET", "/api/projects"): ("projects", 200, "list[Project]", []),
    ("POST", "/api/projects"): ("create", 201, "Project", []),
    ("GET", "/api/folders/place"): ("place", 200, "object", ["path"]),
    ("PUT", "/api/projects/{project_id}/save-to"): ("save_to", 200, "Saved", ["project_id"]),
    ("POST", "/api/projects/{project_id}/sync"): ("sync_again", 200, "Saved", ["project_id"]),
    ("GET", "/api/files/behind"): ("behind", 200, "list[FileWork]", []),
    ("PUT", "/api/files/behind"): ("written", 200, None, []),
    ("GET", "/api/projects/{project_id}/missing"): (
        "missing_labels",
        200,
        "object",
        ["project_id"],
    ),
    ("PUT", "/api/projects/{project_id}/images/{position}/clues"): (
        "set_clues",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("PUT", "/api/projects/{project_id}/mode"): ("set_mode", 200, "Project", ["project_id"]),
    ("GET", "/api/projects/{project_id}/labels"): (
        "labels_of_project",
        200,
        "LabelSummary",
        ["project_id", "source"],
    ),
    ("POST", "/api/projects/{project_id}/refresh"): ("refresh", 200, "Refreshed", ["project_id"]),
    ("GET", "/api/projects/{project_id}"): ("read", 200, "Project", ["project_id"]),
    ("DELETE", "/api/projects/{project_id}"): ("delete", 204, None, ["project_id"]),
    ("PUT", "/api/projects/{project_id}/classes"): ("classes", 200, "Project", ["project_id"]),
    ("PUT", "/api/projects/{project_id}/categories"): (
        "categories",
        200,
        "Project",
        ["project_id"],
    ),
    ("PUT", "/api/projects/{project_id}/hints"): ("hints", 200, "Project", ["project_id"]),
    ("GET", "/api/projects/{project_id}/images/{position}"): (
        "read_image",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("PUT", "/api/projects/{project_id}/images/{position}"): (
        "save",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("GET", "/api/projects/{project_id}/images/{position}/around"): (
        "around",
        200,
        "Around",
        ["project_id", "position"],
    ),
    ("GET", "/api/projects/{project_id}/images/{position}/file"): (
        "image_file",
        200,
        None,
        ["project_id", "position"],
    ),
    ("GET", "/api/projects/{project_id}/images"): (
        "all_images",
        200,
        "list[ImageRecord]",
        ["project_id"],
    ),
    ("PUT", "/api/projects/{project_id}/images/{position}/suggestions"): (
        "suggest",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("POST", "/api/projects/{project_id}/images/{position}/tighten"): (
        "tighten",
        200,
        "Box",
        ["project_id", "position"],
    ),
    ("PUT", "/api/projects/{project_id}/images/{position}/scores"): (
        "score",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("POST", "/api/projects/{project_id}/images/{position}/reviewed"): (
        "reviewed",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("POST", "/api/projects/{project_id}/images/{position}/again"): (
        "label_again",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("PUT", "/api/projects/{project_id}/images/{position}/findings"): (
        "set_findings",
        200,
        "ImageRecord",
        ["project_id", "position"],
    ),
    ("POST", "/api/projects/{project_id}/images/{position}/findings/{finding_id}/dismissed"): (
        "dismiss",
        200,
        "ImageRecord",
        ["project_id", "position", "finding_id"],
    ),
    ("GET", "/api/projects/{project_id}/next-unsure"): (
        "next_unsure",
        200,
        "object",
        ["project_id", "after"],
    ),
    ("GET", "/api/projects/{project_id}/next-unlabelled"): (
        "next_unlabelled",
        200,
        "object",
        ["project_id", "after"],
    ),
    ("PUT", "/api/projects/{project_id}/priorities"): (
        "priorities",
        200,
        "Project",
        ["project_id"],
    ),
    ("GET", "/api/projects/{project_id}/export"): ("export", 200, None, ["project_id"]),
    ("GET", "/api/projects/{project_id}/dataset"): ("dataset", 200, None, ["project_id", "format"]),
    ("GET", "/api/jobs"): ("jobs", 200, "list[Job]", []),
    ("POST", "/api/jobs"): ("add_job", 201, "Job", []),
    ("GET", "/api/worker"): ("worker", 200, "Worker", []),
    ("POST", "/api/jobs/claim"): ("claim", 200, None, []),
    ("GET", "/api/jobs/due"): ("due", 200, "Due", []),
    ("GET", "/api/jobs/{job_id}"): ("job", 200, "Job", ["job_id"]),
    ("PUT", "/api/jobs/{job_id}"): ("change_job", 200, "Job", ["job_id"]),
    ("POST", "/api/jobs/{job_id}/cancel"): ("cancel_job", 200, "Job", ["job_id"]),
}


def shape(op: dict, code: str) -> str | None:
    body = op["responses"][code].get("content", {}).get("application/json", {}).get("schema", {})
    if "items" in body:
        inner = body["items"].get("$ref", body["items"].get("type"))
        return f"list[{inner.rsplit('/', 1)[-1]}]"
    named = body.get("$ref")
    return named.rsplit("/", 1)[1] if named else body.get("type")


def surface(schema: dict) -> dict:
    found = {}
    for path, operations in schema["paths"].items():
        for method, op in operations.items():
            code = next(c for c in op["responses"] if c != "422")
            found[method.upper(), path] = (
                op["operationId"].split("_api_")[0],
                int(code),
                shape(op, code),
                [p["name"] for p in op.get("parameters", [])],
            )
    return found


def test_the_routes_and_their_shapes(client: TestClient) -> None:
    assert surface(client.app.openapi()) == ROUTES


def project(client: TestClient, **extra) -> str:
    body = {"name": "pets", "folder": "pets", "classes": ["cat", "dog"], **extra}
    made = client.post("/api/projects", json=body)
    assert made.status_code == 201, made.text
    return f"/api/projects/{made.json()['id']}"


def test_the_host_is_checked_before_the_content_type(client: TestClient) -> None:
    refused = client.post("/api/projects", content="x", headers={"host": "evil.example"})
    form = client.put("/api/files/behind", content="x")

    assert (refused.status_code, form.status_code) == (400, 415)
    assert form.json() == {"detail": "send application/json"}


@pytest.mark.parametrize(
    "error, status, detail",
    [
        (folders.OutsideRoot("x"), 400, "that folder is not available"),
        (FileNotFoundError("x"), 404, "no such file or folder"),
        (NotADirectoryError("x"), 404, "no such file or folder"),
        (PermissionError("x"), 403, "no permission to read that folder"),
    ],
)
def test_file_errors_have_their_status(
    client: TestClient, monkeypatch, error: Exception, status: int, detail: str
) -> None:
    def fail(*_):
        raise error

    monkeypatch.setattr(folders, "listing", fail)
    answer = client.get("/api/folders")

    assert (answer.status_code, answer.json()) == (status, {"detail": detail})


def test_the_web_app_is_served_beside_the_api(tmp_path: Path, root: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<p>app</p>")
    settings = Settings(
        images_root=root, web_dir=web, sam_dir=root / "none", allowed_hosts=["testserver"]
    )
    with TestClient(create_app(settings, database(tmp_path))) as served:
        assert served.get("/").text == "<p>app</p>"
        assert served.get("/health").json() == {"status": "ok"}
        assert served.get("/api/projects").json() == []


@pytest.mark.parametrize(
    "method, url",
    [
        ("GET", ""),
        ("DELETE", ""),
        ("GET", "/images/0"),
        ("GET", "/next-unsure"),
        ("GET", "/next-unlabelled"),
        ("GET", "/labels"),
        ("GET", "/export"),
        ("GET", "/missing"),
    ],
)
def test_an_unknown_project_or_image_is_not_found(client: TestClient, method, url) -> None:
    answer = client.request(method, f"/api/projects/99{url}")

    assert answer.status_code == 404
    assert answer.json()["detail"] in ("no such project", "no such image")


def test_folder_images_and_thumbnails(client: TestClient, root: Path) -> None:
    def images(**params) -> list[str]:
        return client.get("/api/folders/images", params=params).json()

    assert images(path="pets") == ["pets/a.jpg", "pets/b.png"]
    assert images(path="pets", limit=1) == ["pets/a.jpg"]
    assert images(path="pets", label="dog") == ["pets/b.png"]
    assert client.get("/api/folders/images", params={"path": ""}).status_code == 422
    assert client.get("/api/folders/classes", params={"path": "pets"}).json() == [
        ["dog", 1],
        ["general:cat", 1],
        ["indoor", 1],
    ]
    small = client.get("/api/thumbnail", params={"path": "pets/a.jpg"})
    assert small.headers["content-type"] == "image/jpeg"
    (root / "pets" / "broken.jpg").write_bytes(b"not a picture")
    broken = client.get("/api/thumbnail", params={"path": "pets/broken.jpg"})
    assert (broken.status_code, broken.json()) == (422, {"detail": "not a readable image"})
    assert client.get("/api/thumbnail", params={"path": "pets/no.jpg"}).status_code == 404


def test_where_a_folder_would_save(client: TestClient) -> None:
    assert client.get("/api/folders/place", params={"path": "pets"}).json() == {
        "base": "pets",
        "photos": "pets",
        "in_the_way": {"coco": [], "yolo": []},
    }


def test_a_folder_has_one_project_and_needs_images(client: TestClient, root: Path) -> None:
    url = project(client)
    again = client.post("/api/projects", json={"name": "q", "folder": "pets", "classes": ["cat"]})
    (root / "empty").mkdir()
    empty = client.post("/api/projects", json={"name": "q", "folder": "empty", "classes": ["a"]})

    assert again.status_code == 409
    assert again.json() == {
        "detail": "pets already has this folder's photos",
        "project": int(url.rsplit("/", 1)[1]),
    }
    assert (empty.status_code, empty.json()["detail"]) == (422, "no images in that folder")


def test_reading_boxes_back_needs_the_database(client: TestClient) -> None:
    url = project(client, save_to={"db": False, "coco": True, "yolo": False})
    answer = client.post(f"{url}/sync", json={})

    assert (answer.status_code, answer.json()["detail"]) == (
        409,
        "the database is off for this project",
    )


def test_modes(client: TestClient) -> None:
    url = project(client)

    def enter(**mode):
        return client.put(f"{url}/mode", json=mode)

    none = enter(kind="review")
    assert (none.status_code, none.json()["detail"]) == (422, "no photo of this project is in that")
    assert client.get(url).json()["mode"]["kind"] == "all"
    assert enter(kind="missing").json()["mode"]["kind"] == "missing"
    assert enter(kind="label", labels=["dog"]).json()["mode"]["labels"] == ["dog"]
    around = client.get(f"{url}/images/1/around").json()
    assert around == {"place": 1, "previous": None, "next": None}
    refreshed = client.post(f"{url}/refresh", json={}).json()
    assert (refreshed["added"], refreshed["missing"]) == (0, 0)
    assert enter(kind="similar", paths=["pets/b.png", "nowhere.jpg"]).status_code == 200
    assert enter(kind="all").json()["mode"]["kind"] == "all"


def test_what_is_said_of_a_photo_names_its_classes(client: TestClient) -> None:
    url = project(client)
    bad = client.put(f"{url}/images/0/clues", json={"absent": ["cow"], "added": []})
    hints = client.put(f"{url}/hints", json={"hints": {"cow": {}}})
    missing = client.get(f"{url}/missing").json()
    said = client.put(f"{url}/images/0/clues", json={"absent": ["cat"], "added": []}).json()

    assert (bad.status_code, bad.json()["detail"]) == (422, "unknown class: cow")
    assert (hints.status_code, hints.json()["detail"]) == (422, "unknown class: cow")
    assert said["absent"] == ["cat"]
    assert client.get(f"{url}/missing").json()["photos"] == missing["photos"] - 1
    # A box on it says more than "not there" did.
    saved = client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True}).json()
    assert saved["absent"] == []


def test_a_models_boxes_scores_and_a_persons_tick(client: TestClient) -> None:
    url = project(client)
    boxes = {"boxes": [{**BOX, "width": 500}, {**BOX, "class_name": "cow"}], "by": "m"}

    made = client.put(f"{url}/images/0/suggestions", json=boxes).json()
    assert [(b["width"], b["suggested"]) for b in made["boxes"]] == [(90, True)]
    assert made["suggested_by"] == "m"
    assert client.get(f"{url}/images/0").json()["suggested_by"] == "m"
    stored = made["boxes"][0]
    scored = client.put(f"{url}/images/0/scores", json={"boxes": [{**stored, "score": 0.4}]})
    assert scored.json()["boxes"][0]["score"] == 0.4
    ticked = client.post(f"{url}/images/0/reviewed", json=stored).json()
    assert ticked["boxes"][0]["reviewed"] is True
    again = client.put(f"{url}/images/0/scores", json={"boxes": [{**stored, "score": 0.9}]})
    assert again.json()["boxes"][0]["score"] == 0.4
    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True})
    refused = client.put(f"{url}/images/0/suggestions", json=boxes)
    assert (refused.status_code, refused.json()["detail"]) == (409, "already labelled")


def test_findings_are_dismissed_once(client: TestClient) -> None:
    url = project(client)
    client.put(f"{url}/images/0", json={"boxes": [], "done": True})
    finding = {**BOX, "kind": "missing", "score": 0.9}
    cow = {**finding, "class_name": "cow"}
    found = client.put(f"{url}/images/0/findings", json={"findings": [finding, cow], "by": "m"})
    [kept] = found.json()["findings"]

    assert found.json()["suggested_by"] == "m"
    assert (
        client.post(f"{url}/images/0/findings/{kept['id']}/dismissed", json={}).json()["findings"]
        == []
    )
    gone = client.post(f"{url}/images/0/findings/999/dismissed", json={})
    assert (gone.status_code, gone.json()["detail"]) == (404, "no such finding")


def test_boxes_that_can_be_read_are_not_given_up(client: TestClient) -> None:
    url = project(client)
    answer = client.post(f"{url}/images/0/again", json={})

    assert (answer.status_code, answer.json()["detail"]) == (409, "its boxes can be read")


def test_a_missing_photo_file_is_not_found(client: TestClient, root: Path) -> None:
    url = project(client)
    (root / "pets" / "a.jpg").unlink()

    assert client.get(f"{url}/images/0/file").status_code == 404
    assert client.get(f"{url}/images/0").status_code == 404
    (root / "pets" / "b.png").write_bytes(b"not a picture")
    broken = client.get(f"{url}/images/1")
    assert (broken.status_code, broken.json()["detail"]) == (422, "not a readable image")


def test_tightening(client: TestClient, monkeypatch) -> None:
    url = project(client)
    without = client.post(f"{url}/images/0/tighten", json=BOX)
    seen = []

    def fit(_, image: Image.Image, box: Box) -> Box:
        seen.append((image.size, box.width))
        return box.model_copy(update={"x": 50.0, "width": 80.0})

    monkeypatch.setattr(tighten.Tightener, "available", property(lambda _: True))
    monkeypatch.setattr(tighten.Tightener, "tighten", fit)
    fitted = client.post(f"{url}/images/0/tighten", json={**BOX, "width": 500}).json()

    assert (without.status_code, without.json()["detail"]) == (
        503,
        "the tightening model is not installed",
    )
    assert seen == [((100, 50), 90)]
    assert (fitted["x"], fitted["width"]) == (50, 50)
    assert client.get(f"{url}/images/0").json()["boxes"] == []


def test_the_dataset_download(client: TestClient, root: Path, monkeypatch) -> None:
    url = project(client)
    empty = client.get(f"{url}/dataset", params={"format": "coco"})
    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True})
    exported = client.get(f"{url}/export")
    zipped = client.get(f"{url}/dataset", params={"format": "yolo"})
    written: list[Path] = []

    def fail(_, target: Path, *__) -> None:
        written.append(target)
        raise PermissionError("x")

    monkeypatch.setattr(exporting, "write", fail)
    failed = client.get(f"{url}/dataset", params={"format": "coco"})

    assert (empty.status_code, empty.json()["detail"]) == (422, "nothing is labelled yet")
    number = url.rsplit("/", 1)[1]
    assert exported.headers["content-disposition"] == (
        f'attachment; filename="project-{number}-coco.json"'
    )
    assert zipped.headers["content-type"] == "application/zip"
    assert f'filename="project-{number}-yolo.zip"' in zipped.headers["content-disposition"]
    assert failed.status_code == 403 and not written[0].exists()


def test_jobs_and_the_worker(client: TestClient) -> None:
    url = project(client)
    client.put(f"{url}/images/0", json={"boxes": [BOX], "done": True})
    assert client.get("/api/worker").json() == {"running": False}
    bad = client.post("/api/jobs", json={"kind": "similar", "params": {}})
    params = {"folder": "pets", "examples": ["pets/a.jpg"]}
    job = client.post("/api/jobs", json={"kind": "similar", "params": params})

    assert bad.status_code == 422
    assert job.status_code == 201
    assert job.json()["params"]["example_boxes"] == {"pets/a.jpg": [[10, 5, 20, 10]]}
    assert client.get("/api/jobs/due").json() == {"due": 2}  # the job, and files to write
    assert client.get("/api/worker").json() == {"running": True}
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job.json()["id"]]
    for method, path in (("GET", ""), ("POST", "/cancel")):
        answer = client.request(method, f"/api/jobs/99{path}", json={} if path else None)
        assert (answer.status_code, answer.json()["detail"]) == (404, "no such job")
    assert client.put("/api/jobs/99", json={"message": "x"}).status_code == 404

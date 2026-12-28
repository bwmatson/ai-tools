from pathlib import Path

from fastapi.testclient import TestClient


def make(client: TestClient) -> dict:
    body = {"name": "p", "folder": "pets", "classes": ["cat"]}
    return client.post("/api/projects", json=body).json()


def box(**changes) -> dict:
    return {"class_name": "cat", "x": 1, "y": 1, "width": 10, "height": 10, **changes}


def test_suggestions_are_marked_and_a_person_saving_accepts_them(client: TestClient) -> None:
    project = make(client)["id"]
    url = f"/api/projects/{project}/images/0"
    put = client.put(f"{url}/suggestions", json={"boxes": [box(), box(class_name="dog")]})
    assert [(b["class_name"], b["suggested"]) for b in put.json()["boxes"]] == [("cat", True)]
    assert client.get(url).json()["done"] is False

    # Saving doesn't accept a suggestion, or count its photo as labelled.
    kept = client.put(url, json={"boxes": [box(suggested=True)], "done": True}).json()
    assert (kept["boxes"][0]["suggested"], kept["done"]) == (True, False)
    saved = client.put(url, json={"boxes": [box(suggested=False)], "done": True}).json()
    assert saved["done"] is True
    assert saved["boxes"][0]["suggested"] is False


def test_suggestions_never_replace_a_persons_work(client: TestClient) -> None:
    project = make(client)["id"]
    url = f"/api/projects/{project}/images/0"
    client.put(url, json={"boxes": [], "done": True})
    assert client.put(f"{url}/suggestions", json={"boxes": [box()]}).status_code == 409


def test_a_job_is_validated_then_claimed_once(client: TestClient) -> None:
    project = make(client)["id"]
    assert client.post("/api/jobs", json={"kind": "train", "params": {}}).status_code == 422
    open_setting = {"project_id": project, "settings": {"pretrain_weights": "/etc/passwd"}}
    assert (
        client.post("/api/jobs", json={"kind": "train", "params": open_setting}).status_code == 422
    )

    queued = client.post("/api/jobs", json={"kind": "train", "params": {"project_id": project}})
    assert queued.json()["params"]["settings"]["variant"] == "medium"
    assert client.post("/api/jobs/claim", json={}).json()["id"] == queued.json()["id"]
    assert client.post("/api/jobs/claim", json={}).json() is None

    done = client.put(
        f"/api/jobs/{queued.json()['id']}", json={"status": "done", "result": {"a": 1}}
    )
    assert done.json()["result"] == {"a": 1}


def test_similar_jobs_and_chosen_images_cannot_reach_excluded_files(
    client: TestClient, root: Path
) -> None:
    for path in ("private/deeper/x.jpg", "../secret.jpg", "pets/a.txt"):
        params = {"folder": "pets", "examples": [path]}
        response = client.post("/api/jobs", json={"kind": "similar", "params": params})
        assert response.status_code in (400, 404), path
        chosen = {"name": "n", "classes": ["a"], "paths": [path]}
        assert client.post("/api/projects", json=chosen).status_code in (400, 404), path
        assert client.get("/api/thumbnail", params={"path": path}).status_code in (400, 404)

    chosen = {"name": "n", "classes": ["a"], "paths": ["pets/b.png", "pets/a.jpg"]}
    assert client.post("/api/projects", json=chosen).json()["images"] == 2
    assert client.get("/api/thumbnail", params={"path": "pets/a.jpg"}).status_code == 200
    listed = client.get("/api/folders/images", params={"path": "pets", "label": "dog"}).json()
    assert listed == ["pets/b.png"]

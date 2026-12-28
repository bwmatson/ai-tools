from fastapi.testclient import TestClient


def test_boxes_are_counted_on_labelled_photos_only(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat", "dog"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    box = {"class_name": "cat", "x": 1, "y": 2, "width": 30, "height": 20}
    client.put(f"{url}/images/0", json={"boxes": [box, box], "done": True})
    client.put(f"{url}/images/1", json={"boxes": [{**box, "suggested": True}], "done": False})

    assert client.get(url).json()["class_boxes"] == {"cat": 2}
    assert client.get("/api/projects").json()[0]["class_boxes"] == {"cat": 2}


def test_the_app_says_whether_a_worker_is_there(client: TestClient) -> None:
    assert client.get("/api/worker").json() == {"running": False}

    client.post("/api/jobs/claim", json={})

    assert client.get("/api/worker").json() == {"running": True}

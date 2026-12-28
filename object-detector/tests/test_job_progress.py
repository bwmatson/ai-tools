from fastapi.testclient import TestClient


def test_a_job_keeps_how_far_it_is_and_what_it_said(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    job = client.post(
        "/api/jobs", json={"kind": "suggest", "params": {"project_id": made["id"]}}
    ).json()
    url = f"/api/jobs/{job['id']}"
    client.post("/api/jobs/claim", json={})

    client.put(url, json={"message": "5 of 10 images", "progress": 0.5})

    found = client.get(url).json()
    assert found["progress"] == 0.5
    assert [e["message"] for e in found["history"]] == ["started", "5 of 10 images"]
    assert client.get("/api/jobs").json()[0]["history"] == []
    client.put(url, json={"status": "done", "message": "done"})
    assert client.get(url).json()["progress"] == 1

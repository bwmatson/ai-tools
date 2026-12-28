from types import SimpleNamespace

from fastapi.testclient import TestClient
from src.ml import jobs, main
from src.ml.gpu import GpuBusyError
from src.models import JobStatus


def test_a_job_put_back_waits_before_it_is_due_again(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    job = client.post(
        "/api/jobs", json={"kind": "suggest", "params": {"project_id": made["id"]}}
    ).json()
    assert client.get("/api/jobs/due").json() == {"due": 1}
    client.post("/api/jobs/claim", json={})

    put = {"status": "queued", "message": "waiting", "retry_after_seconds": 300}
    waiting = client.put(f"/api/jobs/{job['id']}", json=put).json()

    assert waiting["status"] == "queued" and waiting["not_before"]
    assert client.get("/api/jobs/due").json() == {"due": 0}
    assert client.post("/api/jobs/claim", json={}).json() is None


def test_a_job_picked_up_again_drops_what_it_was_waiting_for(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    job = client.post(
        "/api/jobs", json={"kind": "suggest", "params": {"project_id": made["id"]}}
    ).json()
    client.put(f"/api/jobs/{job['id']}", json={"message": "waiting for the GPU"})

    assert client.post("/api/jobs/claim", json={}).json()["message"] == "started"


def test_a_busy_llm_queues_the_job_again(monkeypatch) -> None:
    sent = []
    api = SimpleNamespace(job=lambda _: None, update_job=lambda _, update: sent.append(update))
    monkeypatch.setattr(main, "Api", lambda url: api)
    monkeypatch.setattr(main, "make_gpu", lambda settings: None)
    monkeypatch.setattr(jobs, "Context", lambda **_: None)

    def busy(context):
        raise GpuBusyError("in use")

    monkeypatch.setattr(jobs, "run", busy)

    main.run_job(SimpleNamespace(api_url="", retry_seconds=60), 1)

    assert [(u.status, u.retry_after_seconds) for u in sent] == [(JobStatus.QUEUED, 60)]

import subprocess
import sys

from fastapi.testclient import TestClient
from src.ml import main
from src.models import JobStatus


def test_a_stopped_job_stays_stopped(client: TestClient) -> None:
    params = {"folder": "pets", "text": "a cat"}
    queued = client.post("/api/jobs", json={"kind": "similar", "params": params}).json()
    url = f"/api/jobs/{queued['id']}"

    stopped = client.post(f"{url}/cancel", json={}).json()
    # Its process may still report before it is gone.
    late = client.put(url, json={"status": "done", "message": "done", "result": {}}).json()

    assert stopped["status"] == "cancelled" and late["status"] == "cancelled"
    assert late["result"] is None
    assert client.post("/api/jobs/claim", json={}).json() is None
    assert client.post(f"{url}/cancel", json={}).status_code == 409


def test_the_worker_stops_the_process_of_a_stopped_job(monkeypatch) -> None:
    class Stopped:
        def job(self, job_id: int):
            return type("Job", (), {"status": JobStatus.CANCELLED})

    monkeypatch.setattr(main, "IDLE_SECONDS", 0.1)
    # As a job's process is: SIGINT ignored, SIGTERM answered by cleaning up.
    program = """
import signal, sys, time
signal.signal(signal.SIGINT, signal.SIG_IGN)
signal.signal(signal.SIGTERM, lambda *_: sys.exit(7))
print("ready", flush=True)
time.sleep(60)
"""
    child = subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE)
    child.stdout.readline()

    assert main.wait_for(child, Stopped(), 1) == 7

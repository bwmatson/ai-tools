from pathlib import Path

import httpx
import pytest
from src.ml import gpu
from src.ml.gpu import Gpu, GpuBusyError


class Broker:
    """Answers as gpu-broker does, granting after `polls` looks."""

    def __init__(self, polls: int = 0) -> None:
        self.polls = polls
        self.calls: list[tuple[str, str]] = []
        self.away = ["llm-local"]
        self.now = 0.0

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path))
        if request.url.path == "/v1/status":
            away, self.away = self.away, []
            return httpx.Response(200, json={"away": away})
        state = "granted" if self.polls <= 0 else "queued"
        self.polls -= 1
        return httpx.Response(201, json={"id": 1, "state": state, "waiting_for": "no room"})

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def made(broker: Broker, path: Path) -> Gpu:
    client = httpx.Client(base_url="http://b", transport=httpx.MockTransport(broker.handle))
    return Gpu("http://b", "", path, client=client, sleep=broker.sleep, clock=lambda: broker.now)


def test_a_lease_is_waited_for_kept_and_given_back(tmp_path: Path) -> None:
    broker = Broker(polls=2)
    card = made(broker, tmp_path)

    with card.exclusive():
        card.acquire(10_000)
        card.acquire(3_500)  # already big enough

    assert [method for method, _ in broker.calls] == ["POST", "GET", "GET", "DELETE"]


def test_no_room_in_time_leaves_the_queue_and_says_why(tmp_path: Path) -> None:
    broker = Broker(polls=10_000)

    with pytest.raises(GpuBusyError, match="no room"):
        made(broker, tmp_path).acquire(10_000)

    assert broker.calls[-1] == ("DELETE", "/v1/leases/1")
    assert broker.now == gpu.WAIT_SECONDS


def test_waiting_for_the_llm_ends_when_it_is_back(tmp_path: Path) -> None:
    broker = Broker()

    made(broker, tmp_path).wait_for_llm()

    assert broker.calls == [("GET", "/v1/status")] * 2


def test_an_unreachable_broker_queues_the_job_and_a_wrong_key_fails_it(tmp_path: Path) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    def answering(transport) -> Gpu:
        return Gpu("", "", tmp_path, client=httpx.Client(base_url="http://b", transport=transport))

    with pytest.raises(GpuBusyError, match="reached"):
        answering(httpx.MockTransport(down)).acquire(1)
    with pytest.raises(RuntimeError, match="refused") as refused:
        answering(httpx.MockTransport(lambda _: httpx.Response(401))).acquire(1)
    assert not isinstance(refused.value, GpuBusyError)

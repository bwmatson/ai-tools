import ipaddress
import socket
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fakes.probe_service import SERVICE_KEY, ProbeService, serving

# `eval` is not a package of the wheel, so the tests find it beside `src/`.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class SocketGuard:
    """What the guard refused: (host, port) of each connection off this machine."""

    def __init__(self) -> None:
        self.refused: list[tuple[str, int]] = []


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


@pytest.fixture(autouse=True)
def socket_guard(request, monkeypatch) -> SocketGuard:
    """Any connection to an address other than loopback fails and is recorded, in every test
    but an `e2e` one."""
    guard = SocketGuard()
    if request.node.get_closest_marker("e2e"):
        return guard
    real_connect = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and not _is_loopback(address[0]):
            guard.refused.append((address[0], address[1]))
            raise OSError(f"socket guard: outbound connection to {address[0]}:{address[1]}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    return guard


@pytest.fixture
def results_dir(monkeypatch, tmp_path) -> Path:
    """An empty results directory and working directory, so no developer `.env` leaks in."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "results"
    monkeypatch.setenv("ASR_EVAL_RESULTS_DIR", str(path))
    return path


@pytest.fixture
def ready_service(monkeypatch, results_dir) -> Iterator[ProbeService]:
    """A ready fake service, with the tool's environment pointed at it."""
    monkeypatch.setenv("ASR_EVAL_API_KEY", SERVICE_KEY)
    with serving(ProbeService(accepted_key=SERVICE_KEY)) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)
        yield service

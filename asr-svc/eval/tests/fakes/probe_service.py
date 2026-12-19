"""A loopback HTTP stand-in for the service's `/health` and `/v1/models`.

It speaks raw HTTP, the way the real routes answer (`asr-svc/src/routes/health.py`):
`/health` is open and says `{"ready": bool}` with 200 or 503; `/v1/models` is
behind `X-Api-Key` and answers 401 without the right one. It records every
path asked for, so a test can tell what the tool requested and in what order.
"""

import json
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

MODELS = [
    {"id": "nvidia/asr-model", "revision": "a" * 40},
    {"id": "nvidia/diarizer-model", "revision": "b" * 40},
]


SERVICE_KEY = "service-key"


class ProbeService:
    """`health_status` and `models_body` override the answers, for a service that is not ours."""

    def __init__(
        self,
        *,
        ready: bool = True,
        accepted_key: str | None = SERVICE_KEY,
        health_status: int | None = None,
        models_body: bytes | None = None,
    ) -> None:
        self.ready = ready
        self.accepted_key = accepted_key
        self.health_status = health_status
        self.models_body = models_body
        self.requested: list[str] = []
        self.url = ""


def _handler_for(service: ProbeService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            service.requested.append(self.path)
            if self.path == "/health":
                status = service.health_status or (200 if service.ready else 503)
                self._send(status, json.dumps({"ready": service.ready}).encode())
            elif self.path == "/v1/models":
                if self.headers.get("X-Api-Key") != service.accepted_key:
                    self._send(401, json.dumps({"detail": "Invalid or missing API key"}).encode())
                else:
                    listing = json.dumps({"object": "list", "data": MODELS}).encode()
                    self._send(200, service.models_body or listing)
            else:
                self._send(404, json.dumps({"detail": "Not Found"}).encode())

        def _send(self, status: int, payload: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return None

    return Handler


@contextmanager
def serving(service: ProbeService) -> Iterator[ProbeService]:
    """Serve on a free loopback port until the block ends; the thread is joined."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(service))
    service.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield service
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def closed_port_url() -> str:
    """A loopback URL nothing listens on: a port that was just free."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}"

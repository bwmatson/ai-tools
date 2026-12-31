"""A loopback stand-in for the hub's HTTP API, speaking the wire shape the real one does:
`GET /api/datasets/<id>/auth-check` and `GET /api/datasets/<id>/revision/<rev>`, with the
status and the `X-Error-Code` header `huggingface_hub` turns into its error classes.
"""

import json
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

ROUTE = re.compile(
    r"/api/datasets/(?P<id>[^/]+/[^/?]+)/(?P<route>auth-check|revision/(?P<rev>[^/?]+))"
)


class FakeHfEndpoint:
    """`gated`: ids that answer 403 GatedRepo. `missing_repos`: ids that answer 404 RepoNotFound.
    `missing_revisions`: (id, revision) pairs that answer 404 RevisionNotFound. `broken`: every
    request answers 500."""

    def __init__(
        self,
        *,
        gated: Iterable[str] = (),
        missing_repos: Iterable[str] = (),
        missing_revisions: Iterable[tuple[str, str]] = (),
        broken: bool = False,
    ) -> None:
        self.gated = set(gated)
        self.missing_repos = set(missing_repos)
        self.missing_revisions = set(missing_revisions)
        self.broken = broken
        self.requested: list[str] = []
        self.url = ""


def _answer(endpoint: FakeHfEndpoint, path: str) -> tuple[int, dict, str | None]:
    """The status, body and `X-Error-Code` the hub would give for `path`."""
    match = ROUTE.fullmatch(path.split("?")[0])
    if endpoint.broken or not match:
        return 500 if endpoint.broken else 404, {"error": "Not Found"}, None
    dataset, revision = match["id"], match["rev"]
    if dataset in endpoint.missing_repos:
        return 404, {"error": "Repository not found"}, "RepoNotFound"
    if dataset in endpoint.gated:
        return 403, {"error": "Access to dataset is restricted"}, "GatedRepo"
    if revision and (dataset, revision) in endpoint.missing_revisions:
        return 404, {"error": "Invalid rev id"}, "RevisionNotFound"
    return 200, {"id": dataset, "sha": revision or "", "private": False}, None


def _handler_for(endpoint: FakeHfEndpoint) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            endpoint.requested.append(self.path)
            self._send(*_answer(endpoint, self.path))

        def _send(self, status: int, body: dict, error_code: str | None = None) -> None:
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            if error_code:
                self.send_header("X-Error-Code", error_code)
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return None

    return Handler


@contextmanager
def serving(endpoint: FakeHfEndpoint) -> Iterator[FakeHfEndpoint]:
    """Serve on a free loopback port until the block ends; the thread is joined."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(endpoint))
    endpoint.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield endpoint
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

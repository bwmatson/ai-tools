"""The server the container runs: uvicorn with the session's ping options, and
the going-away step run before the server touches its connections.

uvicorn closes every open connection (code 1012) before it runs the app's
lifespan shutdown, so the notice to the sessions cannot wait for the lifespan."""

import socket

import uvicorn
from fastapi import FastAPI

from .session.shutdown import going_away
from .session.timers import ping_options
from .settings import Settings


class Server(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, app: FastAPI) -> None:
        super().__init__(config)
        self._app = app

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        await going_away(self._app)
        await super().shutdown(sockets)


def build_config(app: FastAPI, settings: Settings, **options) -> uvicorn.Config:
    return uvicorn.Config(app, **ping_options(settings), **options)


def serve(app: FastAPI, settings: Settings, **options) -> Server:
    """The server for `app`; run it with `await server.serve()`."""
    return Server(build_config(app, settings, **options), app)

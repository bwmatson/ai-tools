"""The stop signal: what the app's lifespan runs when the service is stopping."""

import asyncio

from fastapi import FastAPI


async def going_away(app: FastAPI) -> None:
    """Tell every open session `going_away`, flush it and close it with 1001,
    and return once each has finished."""
    sessions = list(app.state.sessions)
    for session in sessions:
        session.stop()
    await asyncio.gather(*(session.finished.wait() for session in sessions))

"""`/v1/stream`: the live-session WebSocket."""

from ai_tools_shared.models.asr import CloseCode
from fastapi import APIRouter, WebSocket

from ..auth import check_api_key
from ..session.session import Session

router = APIRouter()


@router.websocket("/v1/stream")
async def stream(ws: WebSocket) -> None:
    if not check_api_key(ws.headers):
        await ws.close()
        return
    state = ws.app.state
    if state.asr_backend is None or state.diarizer_backend is None:
        await ws.close(code=CloseCode.internal_error)
        return
    session = Session(
        ws,
        settings=state.settings,
        asr=state.asr_backend,
        diarizer=state.diarizer_backend,
        clock=state.clock,
        slots=state.slots,
        residency=state.residency,
    )
    state.sessions.add(session)
    try:
        await session.run()
    finally:
        state.sessions.discard(session)

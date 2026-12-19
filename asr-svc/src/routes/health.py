"""`/health` (open) and `/v1/models` (behind the key)."""

from ai_tools_shared.models.asr import ModelInfo, ModelList
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..auth import require_api_key

router = APIRouter()


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    ready = request.app.state.ready.is_set()
    return JSONResponse({"ready": ready}, status_code=200 if ready else 503)


@router.get("/v1/models", dependencies=[Depends(require_api_key)])
async def list_models(request: Request) -> ModelList:
    settings = request.app.state.settings
    return ModelList(
        data=[
            ModelInfo(id=settings.asr_model_id, revision=settings.asr_model_revision),
            ModelInfo(id=settings.asr_diarizer_model_id, revision=settings.asr_diarizer_revision),
        ]
    )

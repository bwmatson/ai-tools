"""A project's labelled photos, to take elsewhere."""

import asyncio
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from shared.db import retry_db_call
from starlette.background import BackgroundTask

from src import coco, exporting
from src.models import DatasetFormat
from src.routes import lookups
from src.routes.state import State

router = APIRouter()


@router.get("/api/projects/{project_id}/export")
@retry_db_call()
async def export(state: State, project_id: int) -> JSONResponse:
    async with state.database.transaction() as db:
        classes, images = await lookups.labelled_photos(state, db, project_id)
    return JSONResponse(
        coco.export(classes, images),
        headers={"content-disposition": f'attachment; filename="project-{project_id}-coco.json"'},
    )


@router.get("/api/projects/{project_id}/dataset")
@retry_db_call()
async def dataset(state: State, project_id: int, format: DatasetFormat) -> FileResponse:
    async with state.database.transaction() as db:
        classes, images = await lookups.labelled_photos(state, db, project_id)
    if not images:
        raise HTTPException(422, "nothing is labelled yet")
    if not any(i.usable for i in images):
        raise HTTPException(422, f"no boxes can be read: {images[0].read_error}")
    handle, name = tempfile.mkstemp(suffix=".zip")
    os.close(handle)
    target = Path(name)
    try:
        await asyncio.to_thread(exporting.write, state.root, target, format, classes, images)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return FileResponse(
        target,
        media_type="application/zip",
        filename=f"project-{project_id}-{format}.zip",
        background=BackgroundTask(target.unlink, missing_ok=True),
    )

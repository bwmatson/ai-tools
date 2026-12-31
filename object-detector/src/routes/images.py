"""One photo and what a person does with its boxes."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from shared.db import retry_db_call

from src import folders
from src.db.database import Repositories
from src.models import Annotations, Around, Box, ImageRecord
from src.routes import lookups
from src.routes.state import State

router = APIRouter()


@router.get("/api/projects/{project_id}/images/{position}")
@retry_db_call()
async def read_image(state: State, project_id: int, position: int) -> ImageRecord:
    async with state.database.transaction() as db:
        return await lookups.measured(state, db, project_id, position)


@router.get("/api/projects/{project_id}/images/{position}/around")
@retry_db_call()
async def around(state: State, project_id: int, position: int) -> Around:
    async with state.database.transaction() as db:
        await lookups.image(state, db, project_id, position)
        mode = (await lookups.project(db, project_id)).mode.kind
        return await db.images.around(project_id, position, mode)


@router.get("/api/projects/{project_id}/images/{position}/file")
@retry_db_call()
async def image_file(state: State, project_id: int, position: int) -> FileResponse:
    async with state.database.transaction() as db:
        record = await lookups.image(state, db, project_id, position)
    path = folders.resolve(state.root, record.path)
    if not path.is_file():
        raise FileNotFoundError(path)
    return FileResponse(path)


@router.get("/api/projects/{project_id}/images")
@retry_db_call()
async def all_images(state: State, project_id: int) -> list[ImageRecord]:
    """Every image with its boxes, for the worker."""
    async with state.database.transaction() as db:
        one = await lookups.project(db, project_id)
        return await lookups.filled(state, one, await db.images.of_project(project_id))


async def _forget_absent(db: Repositories, record: ImageRecord, boxes: list[Box]) -> None:
    """A box a person has on it says more than "not there" did."""
    there = {b.class_name for b in boxes if not b.suggested}
    if there & set(record.absent):
        absent = [name for name in record.absent if name not in there]
        await db.images.set_clues(record.id, record.labels, absent)


@router.put("/api/projects/{project_id}/images/{position}")
@retry_db_call()
async def save(
    state: State, project_id: int, position: int, annotations: Annotations
) -> ImageRecord:
    async with state.database.transaction() as db:
        names = set((await lookups.project(db, project_id)).classes)
        record = await lookups.measured(state, db, project_id, position)
        if record.read_error:
            raise HTTPException(409, f"its boxes can't be read: {record.read_error}")
        lookups.refuse_unknown((b.class_name for b in annotations.boxes), names)
        # A suggestion stays one until the person accepts it, and a photo
        # with any left isn't labelled: it is not trained on or exported.
        boxes = [lookups.clamp(b, record.width, record.height) for b in annotations.boxes]
        boxes = [lookups.remembered(b, record.boxes) for b in boxes]
        done = annotations.done and not any(b.suggested for b in boxes)
        await db.images.save(record.id, boxes, done)
        # Removing everything from a photo that was confirmed is a change to
        # confirm too; from one that never was, it leaves nothing.
        draft = not done and (record.confirmed or any(not b.suggested for b in boxes))
        await db.images.changed(record.id, draft, record.confirmed or done)
        state.not_before.pop(record.id, None)
        await _forget_absent(db, record, boxes)
        await db.images.settle(record.id, boxes)
        return await lookups.image(state, db, project_id, position)


@router.post("/api/projects/{project_id}/images/{position}/again")
async def label_again(state: State, project_id: int, position: int, _: dict) -> ImageRecord:
    """Give up on boxes that can't be read: the photo is unlabelled again."""
    async with state.database.transaction() as db:
        record = await lookups.image(state, db, project_id, position)
        if not record.read_error:
            raise HTTPException(409, "its boxes can be read")
        await db.images.save(record.id, [], False)
        await db.images.changed(record.id, draft=False, confirmed=False)
        return await lookups.image(state, db, project_id, position)

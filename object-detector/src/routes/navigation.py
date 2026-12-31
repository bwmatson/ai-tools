"""Which photos to work through, their order, and what their labels say."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from shared.db import retry_db_call

from src import folders
from src.clues import added_in, with_added
from src.models import Clues, ImageRecord, NewMode, Priorities, Project
from src.routes import labelled, lookups
from src.routes.state import State

router = APIRouter()


@router.get("/api/projects/{project_id}/missing")
@retry_db_call()
async def missing_labels(state: State, project_id: int) -> dict[str, int]:
    """How many photos have a label without a box."""
    async with state.database.transaction() as db:
        return {"photos": len(await labelled.unsettled(db, project_id))}


@router.put("/api/projects/{project_id}/images/{position}/clues")
async def set_clues(state: State, project_id: int, position: int, new: Clues) -> ImageRecord:
    """What a person says is, or isn't, on the photo. Changes no box."""
    async with state.database.transaction() as db:
        record = await lookups.image(state, db, project_id, position)
        before = {*record.absent, *added_in(record.labels)}
        names = {*new.absent, *new.added}
        classes = (await lookups.project(db, project_id)).classes
        lookups.refuse_unknown(names - before, classes)
        labels = with_added(record.labels, new.added)
        await db.images.set_clues(record.id, labels, sorted(set(new.absent)))
        return await lookups.image(state, db, project_id, position)


@router.put("/api/projects/{project_id}/mode")
async def set_mode(state: State, project_id: int, new: NewMode) -> Project:
    """Which photos to work through. Changes nothing on them."""
    async with state.database.transaction() as db:
        await lookups.project(db, project_id)
        if not await labelled.enter(db, project_id, new, new.paths):
            # The transaction is undone, so the mode stays as it was.
            raise HTTPException(422, "no photo of this project is in that")
        await db.projects.set_mode(project_id, new)
        return await lookups.project(db, project_id)


@router.get("/api/projects/{project_id}/labels")
async def labels_of_project(
    state: State, project_id: int, source: Annotated[list[str] | None, Query()] = None
) -> folders.LabelSummary:
    async with state.database.transaction() as db:
        uses = (await lookups.project(db, project_id)).categories
        found = await labelled.project_labels(db, project_id)
        return folders.summarise(found, source or [], uses)


@router.get("/api/projects/{project_id}/next-unsure")
@retry_db_call()
async def next_unsure(state: State, project_id: int, after: int = -1) -> dict:
    async with state.database.transaction() as db:
        await lookups.project(db, project_id)
        return {"position": await db.images.next_unsure(project_id, after)}


@router.get("/api/projects/{project_id}/next-unlabelled")
@retry_db_call()
async def next_unlabelled(state: State, project_id: int, after: int = -1) -> dict[str, int | None]:
    async with state.database.transaction() as db:
        mode = (await lookups.project(db, project_id)).mode.kind
        return {"position": await db.images.next_unlabelled(project_id, after, mode)}


@router.put("/api/projects/{project_id}/priorities")
async def priorities(state: State, project_id: int, new: Priorities) -> Project:
    """The order to label photos in; none at all goes back to the folder's."""
    async with state.database.transaction() as db:
        await lookups.project(db, project_id)
        await db.images.set_priorities(project_id, new.positions)
        return await lookups.project(db, project_id)

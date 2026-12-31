"""Where a project's boxes are kept, and the worker's writing of them."""

import asyncio
import time

from fastapi import APIRouter, HTTPException
from shared.db import retry_db_call

from src import folders
from src.db.database import Repositories
from src.models import FileReport, FileWork, Project, Saved, SaveTo
from src.routes import lookups, saved_files
from src.routes.state import State

# How long files that couldn't be written are left before trying again.
WRITE_AGAIN_SECONDS = 300
FILES_AT_ONCE = 200

router = APIRouter()


async def _refuse_shared_folder(state: State, db: Repositories, one: Project) -> None:
    for other in await db.projects.all():
        if other.id != one.id and folders.same_dataset(state.root, other.folder, one.folder):
            raise HTTPException(409, f"{other.name} has the same folder: delete one of them first")


@router.put("/api/projects/{project_id}/save-to")
async def save_to(state: State, project_id: int, new: SaveTo) -> Saved:
    """Where the boxes are kept. Files already written stay when a format is
    unticked; ticking one writes everything done so far. Turning the database
    on reads the files' boxes into it; turned off, it drops those of confirmed
    photos as their files are written and checked."""
    async with state.database.transaction() as db:
        now = await lookups.project(db, project_id)
        if new.formats:
            await _refuse_shared_folder(state, db, now)
        paths = await db.images.paths(project_id)
        saving = await asyncio.to_thread(
            saved_files.start_saving, state, now.saving, new, now.folder, paths
        )
        await db.projects.set_saving(project_id, saving.naming(now.classes))
        old = now.saving.to
        done = Saved(project=now)
        if new.db and not old.db:
            done = await saved_files.sync(state, db, now)
        # Synced ones as well: two formats may have been changed differently.
        if new.formats and (set(new.formats) != set(old.formats) or new.db != old.db):
            await db.images.rewrite(project_id)
            state.not_before.clear()
        return done.model_copy(update={"project": await lookups.project(db, project_id)})


@router.post("/api/projects/{project_id}/sync")
async def sync_again(state: State, project_id: int, _: dict) -> Saved:
    """Read those boxes that are still only in files, once what stopped it is
    put right."""
    async with state.database.transaction() as db:
        now = await lookups.project(db, project_id)
        if not now.saving.to.db:
            raise HTTPException(409, "the database is off for this project")
        return await saved_files.sync(state, db, now)


@router.get("/api/files/behind")
@retry_db_call()
async def behind(state: State) -> list[FileWork]:
    """What the worker is to write, a project at a time."""
    async with state.database.transaction() as db:
        return await saved_files.files_behind(state, db, FILES_AT_ONCE)


@router.put("/api/files/behind")
async def written(state: State, reports: list[FileReport]) -> None:
    """How writing them went."""
    async with state.database.transaction() as db:
        for report in await saved_files.release(state, db, reports):
            if not report.written:
                state.not_before[report.image_id] = time.monotonic() + WRITE_AGAIN_SECONDS
            await db.images.report(report.image_id, report.revision, report.written, report.error)

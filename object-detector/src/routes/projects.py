"""Making, reading and changing projects."""

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from shared.db import retry_db_call

from src import annotation_files, folders
from src.models import (
    Categories,
    Classes,
    DatasetFormat,
    Hints,
    ModeKind,
    NewProject,
    Project,
    Refreshed,
    Saving,
)
from src.routes import labelled, lookups, saved_files
from src.routes.state import State

router = APIRouter()


@router.get("/api/projects")
@retry_db_call()
async def projects(state: State) -> list[Project]:
    async with state.database.transaction() as db:
        return await db.projects.all()


@router.post("/api/projects", status_code=201, response_model=Project)
async def create(state: State, new: NewProject):
    found = await asyncio.to_thread(lambda: labelled.scan(state, labelled.chosen(new.folder)))
    async with state.database.transaction() as db:
        for other in await db.projects.all():
            if folders.same_dataset(state.root, other.folder, new.folder):
                # Two would save different boxes for the same photos.
                detail = f"{other.name} already has this folder's photos"
                return JSONResponse({"detail": detail, "project": other.id}, status_code=409)
        if not found.images:
            raise HTTPException(422, "no images in that folder")
        photos = folders.by_label(found)
        saving = await asyncio.to_thread(
            saved_files.start_saving, state, Saving(), new.save_to, new.folder, list(photos)
        )
        return await db.projects.create(
            new.name,
            new.folder,
            new.classes,
            photos,
            saving.naming(new.classes),
            new.categories,
        )


@router.get("/api/folders/place")
async def place(state: State, path: str) -> dict:
    """Where a project of this folder would save files, and what is in the way."""

    def look() -> dict:
        photos = list(labelled.scan(state, labelled.chosen(path)).images)
        where = annotation_files.place_of(path, photos)
        there = {f: annotation_files.in_the_way(state.root, where, f) for f in DatasetFormat}
        return {**where.model_dump(), "in_the_way": there}

    return await asyncio.to_thread(look)


@router.post("/api/projects/{project_id}/refresh")
async def refresh(state: State, project_id: int, _: dict) -> Refreshed:
    """Add the folder's new photos, and read its label files again."""
    async with state.database.transaction() as db:
        folder = (await lookups.project(db, project_id)).folder
    state.scans.clear()
    found = await asyncio.to_thread(lambda: labelled.scan(state, labelled.chosen(folder)))
    async with state.database.transaction() as db:
        added = await db.images.refresh(project_id, folders.by_label(found))
        now = await lookups.project(db, project_id)
        if now.mode.kind in (ModeKind.LABEL, ModeKind.MISSING):
            await labelled.enter(db, project_id, now.mode, [])
            now = await lookups.project(db, project_id)
        return Refreshed(
            project=now,
            added=added,
            missing=now.images - len(found.images),
            unreadable=found.unreadable,
        )


@router.get("/api/projects/{project_id}")
@retry_db_call()
async def read(state: State, project_id: int) -> Project:
    async with state.database.transaction() as db:
        return await lookups.project(db, project_id)


@router.delete("/api/projects/{project_id}", status_code=204)
async def delete(state: State, project_id: int) -> None:
    async with state.database.transaction() as db:
        await lookups.project(db, project_id)
        await db.projects.delete(project_id)


@router.put("/api/projects/{project_id}/classes")
@retry_db_call()
async def classes(state: State, project_id: int, new: Classes) -> Project:
    async with state.database.transaction() as db:
        await lookups.project(db, project_id)
        in_use = await db.projects.classes_in_use(project_id) - set(new.classes)
        if in_use:
            raise HTTPException(409, f"boxes still use: {', '.join(sorted(in_use))}")
        await db.projects.set_classes(project_id, new.classes)
        now = await lookups.project(db, project_id)
        await db.projects.set_saving(project_id, now.saving.naming(new.classes))
        return await lookups.project(db, project_id)


@router.put("/api/projects/{project_id}/categories")
async def categories(state: State, project_id: int, new: Categories) -> Project:
    """What each category of label does. Changes no label and no box."""
    async with state.database.transaction() as db:
        await lookups.project(db, project_id)
        await db.projects.set_categories(project_id, new.categories)
        now = await lookups.project(db, project_id)
        if now.mode.kind == ModeKind.MISSING:
            await labelled.enter(db, project_id, now.mode, [])
        return await lookups.project(db, project_id)


@router.put("/api/projects/{project_id}/hints")
async def hints(state: State, project_id: int, new: Hints) -> Project:
    """How to look for each class: its description and thresholds."""
    async with state.database.transaction() as db:
        lookups.refuse_unknown(new.hints, (await lookups.project(db, project_id)).classes)
        await db.projects.set_hints(project_id, new.hints)
        return await lookups.project(db, project_id)

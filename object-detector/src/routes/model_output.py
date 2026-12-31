"""What models say of a photo: suggested boxes, confidence, findings, and a
person's answer to them."""

import asyncio

from fastapi import APIRouter, HTTPException
from PIL import Image, ImageOps
from shared.db import retry_db_call

from src import folders
from src.models import Box, Findings, ImageRecord, Suggestions, same_box
from src.routes import lookups
from src.routes.state import State

router = APIRouter()


@router.put("/api/projects/{project_id}/images/{position}/suggestions")
@retry_db_call()
async def suggest(
    state: State, project_id: int, position: int, suggestions: Suggestions
) -> ImageRecord:
    """A model's boxes. Never replaces anything a person did."""
    async with state.database.transaction() as db:
        names = set((await lookups.project(db, project_id)).classes)
        record = await lookups.measured(state, db, project_id, position)
        if record.done or record.draft or any(not b.suggested for b in record.boxes):
            raise HTTPException(409, "already labelled")
        boxes = [
            lookups.clamp(b, record.width, record.height).model_copy(update={"suggested": True})
            for b in suggestions.boxes
            if b.class_name in names
        ]
        await db.images.save(record.id, boxes, False)
        if suggestions.by:
            await db.images.set_suggested_by(record.id, suggestions.by)
        return record.model_copy(update={"boxes": boxes, "suggested_by": suggestions.by})


@router.post("/api/projects/{project_id}/images/{position}/tighten")
async def tighten(state: State, project_id: int, position: int, box: Box) -> Box:
    """The box fitted to what is in it. Nothing is saved."""
    if not state.tightener.available:
        raise HTTPException(503, "the tightening model is not installed")
    async with state.database.transaction() as db:
        record = await lookups.measured(state, db, project_id, position)
    source = folders.image_path(state.root, record.path)

    def run() -> Box:
        with Image.open(source) as opened:
            upright = ImageOps.exif_transpose(opened).convert("RGB")
        return state.tightener.tighten(upright, lookups.clamp(box, record.width, record.height))

    found = await asyncio.to_thread(run)
    return lookups.clamp(found, record.width, record.height)


def _scored(box: Box, scored: list[Box]) -> Box:
    """The box with the model's confidence, unless a person has said it stands."""
    found = next((b for b in scored if same_box(box, b)), None)
    if found and not box.reviewed:
        return box.model_copy(update={"score": found.score})
    return box


@router.put("/api/projects/{project_id}/images/{position}/scores")
@retry_db_call()
async def score(state: State, project_id: int, position: int, scored: Suggestions) -> ImageRecord:
    """A model's confidence in the boxes already there. Changes nothing else."""
    async with state.database.transaction() as db:
        record = await lookups.measured(state, db, project_id, position)
        if record.kept_in:
            return record  # files have no place for it
        boxes = [_scored(box, scored.boxes) for box in record.boxes]
        await db.images.save(record.id, boxes, record.done)
        return record.model_copy(update={"boxes": boxes})


@router.post("/api/projects/{project_id}/images/{position}/reviewed")
@retry_db_call()
async def reviewed(state: State, project_id: int, position: int, box: Box) -> ImageRecord:
    """A person has looked at this box and it stands."""
    async with state.database.transaction() as db:
        record = await lookups.measured(state, db, project_id, position)
        if record.kept_in:
            return record
        boxes = [
            b.model_copy(update={"reviewed": True}) if same_box(b, box) else b for b in record.boxes
        ]
        await db.images.save(record.id, boxes, record.done)
        return record.model_copy(update={"boxes": boxes})


@router.put("/api/projects/{project_id}/images/{position}/findings")
async def set_findings(state: State, project_id: int, position: int, new: Findings) -> ImageRecord:
    """What a model says a labelled photo doesn't have. Those a person dismissed
    before stay dismissed."""
    async with state.database.transaction() as db:
        names = set((await lookups.project(db, project_id)).classes)
        record = await lookups.measured(state, db, project_id, position)
        # It may have been labelled again since the model looked.
        found = [
            lookups.clamp(f, record.width, record.height)
            for f in new.findings
            if record.usable and f.class_name in names and not f.settled(record.boxes)
        ]
        await db.images.set_findings(record.id, found)
        if new.by:
            await db.images.set_suggested_by(record.id, new.by)
        return await lookups.image(state, db, project_id, position)


@router.post("/api/projects/{project_id}/images/{position}/findings/{finding_id}/dismissed")
async def dismiss(
    state: State, project_id: int, position: int, finding_id: int, _: dict
) -> ImageRecord:
    """A person looked: the labels are right."""
    async with state.database.transaction() as db:
        record = await lookups.image(state, db, project_id, position)
        if not await db.images.dismiss(record.id, finding_id):
            raise HTTPException(404, "no such finding")
        return await lookups.image(state, db, project_id, position)

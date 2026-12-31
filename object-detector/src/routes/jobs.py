"""The queue of jobs, and the worker that runs them."""

import time

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from shared.db import retry_db_call

from src import folders
from src.db.database import Repositories
from src.models import (
    JOB_PARAMS,
    Due,
    ImageRecord,
    Job,
    JobStatus,
    JobUpdate,
    NewJob,
    SimilarParams,
    Worker,
)
from src.routes import labelled, lookups, saved_files
from src.routes.state import AppState, State

# An idle worker asks for work every few seconds, and the timer that starts one
# looks for due jobs every minute.
WORKER_QUIET_SECONDS = 150

router = APIRouter()


def _add_boxes(boxes: dict[str, list], record: ImageRecord, classes: list[str]) -> None:
    """Add the photo's boxes of these classes (any, when none are named), once each."""
    for box in record.boxes:
        where = (box.x, box.y, box.width, box.height)
        if not classes or box.class_name in classes:
            if where not in boxes.setdefault(record.path, []):
                boxes[record.path].append(where)


async def _example_boxes(
    state: AppState, db: Repositories, params: SimilarParams
) -> dict[str, list]:
    """The boxes on the examples, from the database and from files."""
    boxes = await db.images.boxes_on(params.examples, params.classes)
    for owner, record in await db.images.in_files_on(params.examples):
        one = await lookups.project(db, owner)
        [record] = await lookups.filled(state, one, [record])
        _add_boxes(boxes, record, params.classes)
    return boxes


@router.post("/api/jobs", status_code=201)
async def add_job(state: State, new: NewJob) -> Job:
    try:
        params = JOB_PARAMS[new.kind].model_validate(new.params)
    except ValidationError as error:
        raise HTTPException(422, str(error)) from error
    if isinstance(params, SimilarParams):
        folders.resolve(state.root, labelled.chosen(params.folder))
        for example in params.examples:
            folders.image_path(state.root, example)
    async with state.database.transaction() as db:
        if project_id := getattr(params, "project_id", None):
            await lookups.project(db, project_id)
        if isinstance(params, SimilarParams):
            boxes = await _example_boxes(state, db, params)
            params = params.model_copy(update={"example_boxes": boxes})
        return await db.jobs.create(new.kind, params.model_dump(mode="json"))


@router.get("/api/jobs")
@retry_db_call()
async def jobs(state: State) -> list[Job]:
    async with state.database.transaction() as db:
        return await db.jobs.newest()


@router.get("/api/worker")
@retry_db_call()
async def worker(state: State) -> Worker:
    async with state.database.transaction() as db:
        # A busy worker doesn't ask for work: its job says it is there.
        busy = any(j.status == JobStatus.RUNNING for j in await db.jobs.newest())
    seen = state.worker_seen
    asked = seen is not None and time.monotonic() - seen < WORKER_QUIET_SECONDS
    return Worker(running=busy or asked)


@router.post("/api/jobs/claim")
async def claim(state: State, _: dict) -> Job | None:
    state.worker_seen = time.monotonic()
    async with state.database.transaction() as db:
        return await db.jobs.claim()


async def _found(db: Repositories, job_id: int) -> Job:
    found = await db.jobs.get(job_id)
    if not found:
        raise HTTPException(404, "no such job")
    return found


@router.get("/api/jobs/due")
@retry_db_call()
async def due(state: State) -> Due:
    """What the worker's timer asks before starting one."""
    state.worker_seen = time.monotonic()
    async with state.database.transaction() as db:
        # Files to write are work for it too.
        return Due(due=await db.jobs.due() + bool(await saved_files.files_behind(state, db, 1)))


@router.get("/api/jobs/{job_id}")
@retry_db_call()
async def job(state: State, job_id: int) -> Job:
    async with state.database.transaction() as db:
        return await _found(db, job_id)


@router.post("/api/jobs/{job_id}/cancel")
async def cancel_job(state: State, job_id: int, _: dict) -> Job:
    async with state.database.transaction() as db:
        await _found(db, job_id)
        if not await db.jobs.cancel(job_id):
            raise HTTPException(409, "that job has already finished")
    async with state.database.transaction() as db:
        return await _found(db, job_id)


@router.put("/api/jobs/{job_id}")
@retry_db_call()
async def change_job(state: State, job_id: int, update: JobUpdate) -> Job:
    async with state.database.transaction() as db:
        await _found(db, job_id)
        await db.jobs.update(job_id, update)
    async with state.database.transaction() as db:
        return await _found(db, job_id)

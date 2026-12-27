"""The repositories and migrations against a real Postgres.

Set OBJECT_DETECTOR_TEST_URL (postgresql+psycopg://...) to a database that may
be written to, never the live one. Everything it creates it deletes.
"""

import asyncio
import os

import pytest
from src.db.database import Database, make_engine
from src.db.migrate import upgrade_head
from src.models import Box, JobKind, JobStatus, JobUpdate

pytestmark = pytest.mark.integration


async def round_trip(url: str) -> None:
    engine = make_engine(url)
    await upgrade_head(engine)
    await upgrade_head(engine)  # nothing left to do
    database = Database(engine)
    async with database.transaction() as db:
        project = await db.projects.create("t", "f", ["cat"], ["f/a.jpg", "f/b.jpg"])
    try:
        async with database.transaction() as db:
            image = await db.images.get(project.id, 0)
            await db.images.set_size(image.id, 100, 50)
            box = Box(class_name="cat", x=1, y=2, width=3, height=4, suggested=True)
            await db.images.save(image.id, [box], True)
        async with database.transaction() as db:
            assert (await db.projects.get(project.id)).done == 1
            assert await db.projects.classes_in_use(project.id) == {"cat"}
            assert await db.images.next_unlabelled(project.id, 1) == 1
            assert (await db.images.of_project(project.id, done_only=True))[0].boxes == [box]
        async with database.transaction() as db:
            job = await db.jobs.create(JobKind.TRAIN, {"project_id": project.id})
        async with database.transaction() as db:
            claimed = await db.jobs.claim()
            assert claimed.status == JobStatus.RUNNING
            await db.jobs.update(job.id, JobUpdate(status=JobStatus.DONE, result={"a": 1}))
        async with database.transaction() as db:
            assert (await db.jobs.get(job.id)).result == {"a": 1}
    finally:
        async with database.transaction() as db:
            await db.projects.delete(project.id)
    async with database.transaction() as db:
        assert await db.images.get(project.id, 0) is None
    await engine.dispose()


def test_a_project_round_trips() -> None:
    url = os.environ.get("OBJECT_DETECTOR_TEST_URL")
    if not url:
        pytest.skip("OBJECT_DETECTOR_TEST_URL is not set")
    asyncio.run(round_trip(url))

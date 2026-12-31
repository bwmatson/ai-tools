"""The repositories and migrations against a real Postgres.

Set OBJECT_DETECTOR_TEST_URL (postgresql+psycopg://...) to a database that may
be written to, never the live one. Everything it creates it deletes.
"""

import asyncio
import os

import pytest
from src.db.database import Database, make_engine
from src.db.migrate import upgrade_head
from src.models import Box, DatasetFormat, JobKind, JobStatus, JobUpdate, Mode, ModeKind, Saving

pytestmark = pytest.mark.integration


async def round_trip(url: str) -> None:
    engine = make_engine(url)
    await upgrade_head(engine)
    await upgrade_head(engine)  # nothing left to do
    database = Database(engine)
    async with database.transaction() as db:
        project = await db.projects.create(
            "t", "f", ["cat"], {"f/a.jpg": {"cat": [""]}, "f/b.jpg": {}}
        )
    try:
        async with database.transaction() as db:
            image = await db.images.get(project.id, 0)
            await db.images.set_size(image.id, 100, 50)
            box = Box(class_name="cat", x=1, y=2, width=3, height=4, suggested=True)
            await db.images.save(image.id, [box], True)
        async with database.transaction() as db:
            assert (await db.projects.get(project.id)).done == 1
            assert await db.projects.classes_in_use(project.id) == {"cat"}
            assert await db.images.next_unlabelled(project.id, 1, ModeKind.ALL) == 1
            assert (await db.images.of_project(project.id, done_only=True))[0].boxes == [box]
        async with database.transaction() as db:
            assert (
                await db.images.refresh(project.id, {"f/a.jpg": {}, "f/c.jpg": {"cat": ["t"]}}) == 1
            )
            assert [labels for *_, labels in await db.images.labelled(project.id)] == [
                {},
                {},
                {"cat": ["t"]},
            ]
            assert await db.images.set_mode(project.id, [2, 0]) == 2
            await db.projects.set_mode(project.id, Mode(kind=ModeKind.SIMILAR, words="a cat"))
            assert await db.images.next_unlabelled(project.id, 2, ModeKind.SIMILAR) == 2
            assert (await db.images.around(project.id, 0, ModeKind.SIMILAR)).previous == 2
            now = await db.projects.get(project.id)
            assert (now.mode.words, now.mode_images, now.mode_done) == ("a cat", 2, 1)
        async with database.transaction() as db:
            await db.projects.set_saving(project.id, Saving(names=["cat"]))
            await db.images.changed(image.id, draft=False, confirmed=True)
            await db.images.rewrite(project.id)
            [behind] = await db.images.behind(project.id, set(), 10)
            assert (behind.revision, behind.written, behind.confirmed) == (2, 0, True)
            assert await db.images.behind(project.id, {image.id}, 10) == []
            await db.images.report(image.id, 1, True, None)
            assert len(await db.images.behind(project.id, set(), 10)) == 1
            await db.images.report(image.id, 2, True, None)
            assert await db.images.behind(project.id, set(), 10) == []
            now = await db.projects.get(project.id)
            assert (now.saving.names, now.drafts) == (["cat"], 0)
        async with database.transaction() as db:
            mine = box.model_copy(update={"suggested": False})
            await db.images.save(image.id, [mine], True)
            [(owner, record)] = await db.images.by_ids([image.id])
            assert (owner, record.boxes) == (project.id, [mine])
            old = record.model_copy(update={"revision": record.revision - 1})
            await db.images.keep_in_files(old, DatasetFormat.COCO, {"cat": 1})
            assert (await db.images.get(project.id, 0)).boxes == [mine]
            await db.images.keep_in_files(record, DatasetFormat.COCO, {"cat": 1})
        async with database.transaction() as db:
            kept = await db.images.get(project.id, 0)
            assert (kept.kept_in, kept.boxes) == ("coco", [])
            now = await db.projects.get(project.id)
            assert (now.in_files, now.class_boxes) == (1, {"cat": 1})
            assert await db.projects.classes_in_use(project.id) == {"cat"}
            assert await db.images.boxed("f") == [("f/a.jpg", "cat")]
            assert len(await db.images.in_files_on(["f/a.jpg"])) == 1
            assert await db.images.take_back(kept, [mine])
        async with database.transaction() as db:
            back = await db.images.get(project.id, 0)
            assert (back.kept_in, back.boxes) == (None, [mine])
            await db.images.set_clues(back.id, {"dog": ["added here"]}, ["cat"])
            assert await db.images.absent(project.id) == {"f/a.jpg": ["cat"]}
            await db.images.refresh(project.id, {"f/a.jpg": {"cat": [""]}})
            [(_, _, labels), *_] = await db.images.labelled(project.id)
            assert labels == {"cat": [""], "dog": ["added here"]}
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

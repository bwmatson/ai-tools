"""Keeping boxes in files with the photos: choosing where, what the worker is to
write, and reading them back."""

from collections import Counter
from pathlib import Path

from fastapi import HTTPException

from src import annotation_files
from src import labels as naming
from src.annotation_reader import same_boxes
from src.db.database import Repositories
from src.models import (
    Box,
    DatasetFormat,
    FileItem,
    FileReport,
    FileState,
    FileWork,
    ImageRecord,
    Place,
    Project,
    Saved,
    SaveTo,
    Saving,
    Unread,
)
from src.routes import lookups
from src.routes.state import AppState


def start_saving(
    state: AppState, saving: Saving, to: SaveTo, folder: str, paths: list[str]
) -> Saving:
    """The project's saving with this choice, if nothing is in its way. Reads
    the drive, so runs off the loop."""
    place = saving.place or annotation_files.place_of(folder, paths)
    outside = [p for p in paths if not Path(p).is_relative_to(place.photos)]
    if to.formats and outside:
        raise HTTPException(409, f"{outside[0]} is outside {place.photos}")
    for format in to.formats:
        if format in saving.made:
            continue
        if found := annotation_files.in_the_way(state.root, place, format):
            name = format.value.upper()
            raise HTTPException(
                409,
                f"{place.base} already has {' and '.join(found)}, which saving as "
                f"{name} would replace. Move it away, or untick {name}.",
            )
    made = list(dict.fromkeys([*saving.made, *to.formats]))
    return saving.model_copy(update={"to": to, "place": place, "made": made})


async def _just_written(
    db: Repositories, written: dict[int, FileReport]
) -> dict[int, list[ImageRecord]]:
    """By project, the confirmed photos whose files are up to date."""
    by_project: dict[int, list[ImageRecord]] = {}
    for project_id, record in await db.images.by_ids(list(written)):
        if record.done and record.revision == written[record.id].revision:
            by_project.setdefault(project_id, []).append(record)
    return by_project


async def _drop_read_back(
    state: AppState,
    db: Repositories,
    one: Project,
    images: list[ImageRecord],
    written: dict[int, FileReport],
) -> dict[int, str]:
    """Drop the boxes of those whose file reads back the same. Why the others
    stay, by id."""
    to = one.saving.to
    if to.db or not to.main:
        return {}
    filled = await lookups.filled(state, one, images)
    moving = [i for i in filled if i.kept_in != to.main and i.usable]
    found = await lookups.read_files(state, one, to.main, moving)
    failed: dict[int, str] = {}
    for record in moving:
        there = found[record.id]
        if not there.error and same_boxes(record.boxes, there.boxes, record):
            counts = Counter(b.class_name for b in record.boxes)
            await db.images.keep_in_files(record, to.main, dict(counts))
        elif not written[record.id].error:
            why = there.error or "its file has other boxes"
            failed[record.id] = f"{why}, so they stay in the database for now"
    return failed


async def release(state: AppState, db: Repositories, reports: list[FileReport]) -> list[FileReport]:
    """Drop from the database the boxes just written, where the project keeps
    them only in files: once they have been read back and are the same. The
    reports, with those that weren't as not written."""
    written = {r.image_id: r for r in reports if r.written}
    failed: dict[int, str] = {}
    for project_id, images in (await _just_written(db, written)).items():
        one = await lookups.project(db, project_id)
        failed |= await _drop_read_back(state, db, one, images, written)
    return [
        r.model_copy(update={"written": False, "error": failed[r.image_id]})
        if r.image_id in failed
        else r
        for r in reports
    ]


async def _take_from_files(
    state: AppState, db: Repositories, one: Project, images: list[ImageRecord]
) -> tuple[int, list[Unread]]:
    """Boxes only files have, into the database: how many, and what couldn't be read."""
    created = 0
    unread = []
    for record, now in zip(images, await lookups.filled(state, one, images), strict=True):
        if not record.kept_in:
            continue
        if now.read_error:
            unread.append(Unread(position=now.position, path=now.path, error=now.read_error))
        else:
            created += await db.images.take_back(record, now.boxes)
    return created, unread


async def _unknown_classes(state: AppState, one: Project, images: list[ImageRecord]) -> set[str]:
    unknown: set[str] = set()
    for format in DatasetFormat:
        kept = [i for i in images if i.kept_in == format]
        for there in (await lookups.read_files(state, one, format, kept)).values() if kept else []:
            unknown |= set(there.unknown)
    return unknown


async def _take_changes(
    state: AppState, db: Repositories, one: Project, images: list[ImageRecord]
) -> int:
    """Where the database still has the boxes too, take what was changed in the
    files. How many photos."""
    main = one.saving.to.main
    if not main:
        return 0
    updated = 0
    here = [i for i in images if not i.kept_in and i.revision and i.written >= i.revision]
    found = await lookups.read_files(state, one, main, here)
    for record in here:
        there = found[record.id]
        if not there.error and not same_boxes(record.boxes, there.boxes, record):
            boxes = [lookups.remembered(Box(**b.model_dump()), record.boxes) for b in there.boxes]
            updated += await db.images.take_back(record, boxes)
    return updated


async def sync(state: AppState, db: Repositories, before: Project) -> Saved:
    """Bring the files' boxes of confirmed photos into the database. Drafts are
    newer work, and photos with a change still to be written are too."""
    images = await db.images.of_project(before.id, done_only=True)
    created, unread = await _take_from_files(state, db, before, images)
    unknown = await _unknown_classes(state, before, images)
    updated = await _take_changes(state, db, before, images)
    return Saved(
        project=await lookups.project(db, before.id),
        created=created,
        updated=updated,
        unread=unread,
        classes=sorted(unknown),
    )


def _problem(image: ImageRecord, photos: str) -> str | None:
    """Why this photo's files can't be written."""
    if not Path(image.path).is_relative_to(photos):
        return f"it is outside {photos}, which the files are for"
    # Its boxes aren't known, and must not be written as none.
    return image.read_error


def _item(one: Project, image: ImageRecord, sharing: dict[str, list[str]]) -> FileItem:
    same = sharing[annotation_files.yolo_name(image.path).casefold()]
    other = next((p for p in same if p != image.path), None)
    state = FileState.DRAFT if image.draft else FileState.NONE
    return FileItem(
        image_id=image.id,
        revision=image.revision,
        file_name=annotation_files.name_in(one.saving.place, image.path),
        width=image.width,
        height=image.height,
        state=FileState.CONFIRMED if image.done else state,
        boxes=[Place(**b.model_dump(include=set(Place.model_fields))) for b in image.boxes],
        labels=naming.entries(image.labels),
        problem=_problem(image, one.saving.place.photos),
        shares_name_with=other and annotation_files.name_in(one.saving.place, other),
    )


async def _file_work(
    state: AppState, db: Repositories, one: Project, images: list[ImageRecord]
) -> FileWork:
    # Photos YOLO would give one file. Windows drives ignore case.
    sharing: dict[str, list[str]] = {}
    for path in await db.images.paths(one.id):
        sharing.setdefault(annotation_files.yolo_name(path).casefold(), []).append(path)
    return FileWork(
        project_id=one.id,
        place=one.saving.place,
        formats=one.saving.to.formats,
        names=one.saving.names,
        items=[_item(one, i, sharing) for i in await lookups.filled(state, one, images)],
    )


async def files_behind(state: AppState, db: Repositories, limit: int) -> list[FileWork]:
    work = []
    for one in await db.projects.all():
        if one.saving.to.formats and one.saving.place:
            if images := await db.images.behind(one.id, state.waiting(), limit):
                work.append(await _file_work(state, db, one, images))
    return work

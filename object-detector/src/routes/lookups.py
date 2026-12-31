"""Finding a project and its photos, with the boxes wherever they are kept."""

import asyncio
from collections.abc import Iterable

from fastapi import HTTPException

from src import folders
from src.annotation_reader import Found
from src.clues import Matcher
from src.db.database import Repositories
from src.models import Box, DatasetFormat, ImageRecord, Place, Project, same_box
from src.routes.state import AppState


def clamp[P: Place](box: P, width: int, height: int) -> P:
    x, y = min(box.x, width - 1), min(box.y, height - 1)
    return box.model_copy(
        update={
            "x": x,
            "y": y,
            "width": min(box.width, width - x),
            "height": min(box.height, height - y),
        }
    )


def remembered(box: Box, before: list[Box]) -> Box:
    """The box with the score and review it had, if it hasn't changed."""
    old = next((b for b in before if same_box(box, b)), None)
    # Accepting a suggestion is a person looking at it.
    accepted = bool(old and old.suggested and not box.suggested)
    return box.model_copy(
        update={
            "score": old and old.score,
            "reviewed": accepted or bool(old and old.reviewed),
            "from_label": bool(old and old.from_label),
        }
    )


def refuse_unknown(names: Iterable[str], known: Iterable[str]) -> None:
    """422, naming the classes the project doesn't have."""
    if unknown := set(names) - set(known):
        raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")


async def project(db: Repositories, project_id: int) -> Project:
    found = await db.projects.get(project_id)
    if not found:
        raise HTTPException(404, "no such project")
    return found


async def read_files(
    state: AppState, one: Project, format: DatasetFormat, images: list[ImageRecord]
) -> dict[int, Found]:
    return await asyncio.to_thread(state.reader.read, one.saving, format, one.classes, images)


async def filled(state: AppState, one: Project, images: list[ImageRecord]) -> list[ImageRecord]:
    """The photos, with the boxes only files have read from there."""
    found: dict[int, Found] = {}
    for format in DatasetFormat:
        if kept := [i for i in images if i.kept_in == format]:
            found |= await read_files(state, one, format, kept)
    return [
        i.model_copy(
            update={
                "boxes": [Box(**b.model_dump()) for b in found[i.id].boxes],
                "read_error": found[i.id].error,
            }
        )
        if i.id in found
        else i
        for i in images
    ]


async def image(state: AppState, db: Repositories, project_id: int, position: int) -> ImageRecord:
    found = await db.images.get(project_id, position)
    if not found:
        raise HTTPException(404, "no such image")
    one = await project(db, project_id)
    [found] = await filled(state, one, [found])
    matcher = Matcher(one.classes, one.class_hints, one.categories)
    said = {"clues": matcher.clues(found.labels), "context": matcher.context(found.labels)}
    return found.model_copy(update=said)


async def measured(
    state: AppState, db: Repositories, project_id: int, position: int
) -> ImageRecord:
    """The image, with its size read from the file the first time."""
    record = await image(state, db, project_id, position)
    if record.width is None:
        path = folders.resolve(state.root, record.path)
        try:
            width, height = await asyncio.to_thread(folders.image_size, path)
        except FileNotFoundError:
            raise
        except OSError as error:
            raise HTTPException(422, "not a readable image") from error
        await db.images.set_size(record.id, width, height)
        record = record.model_copy(update={"width": width, "height": height})
    return record


async def labelled_photos(
    state: AppState, db: Repositories, project_id: int
) -> tuple[list[str], list[ImageRecord]]:
    """The classes and confirmed photos, to export."""
    one = await project(db, project_id)
    images = await filled(state, one, await db.images.of_project(project_id, done_only=True))
    return one.classes, images

"""What photos are labelled with, and which photos that puts in a mode."""

import asyncio
import time

from fastapi import HTTPException

from src import folders
from src.clues import Matcher
from src.db.database import Repositories
from src.models import Mode, ModeKind
from src.routes import lookups
from src.routes.state import AppState

SCAN_KEPT_SECONDS = 300


def chosen(path: str) -> str:
    # Walking every drive would take hours.
    if not path.strip("/."):
        raise HTTPException(422, "choose a folder first")
    return path


def scan(state: AppState, path: str) -> folders.LabelScan:
    """The last folder's labels are kept a while: ticking a source or starting
    the project need not read every file again."""
    found = state.scans.get(path)
    if not found or time.monotonic() - found[0] > SCAN_KEPT_SECONDS:
        result = folders.scan_labels(state.root, path)
        state.scans.clear()
        state.scans[path] = found = (time.monotonic(), result)
    return found[1]


async def _boxed(state: AppState, folder: str) -> list[tuple[str, str]]:
    async with state.database.transaction() as db:
        return await db.images.boxed(folder.strip("/"))


async def labelled(state: AppState, path: str) -> folders.LabelScan:
    """What the folder's photos are labelled with: by the files beside them,
    and by the boxes drawn on them in any project."""
    found = await asyncio.to_thread(lambda: scan(state, chosen(path)))
    return folders.with_boxes(found, await _boxed(state, path))


async def project_labels(db: Repositories, project_id: int) -> folders.LabelScan:
    """What the project's photos are labelled with, by the files beside them as
    last read, and by the boxes drawn on them."""
    photos = await db.images.labelled(project_id)
    kept = {path: folders.by_source(labels) for _, path, labels in photos}
    stored = folders.LabelScan(images=kept, unreadable=0)
    return folders.with_boxes(stored, await db.images.boxed_in(project_id))


async def unsettled(db: Repositories, project_id: int) -> list[int]:
    """Positions of the photos with a label that has no box yet."""
    one = await lookups.project(db, project_id)
    matcher = Matcher(one.classes, one.class_hints, one.categories)
    boxed: dict[str, set[str]] = {}
    for path, name in await db.images.boxed_in(project_id):
        boxed.setdefault(path, set()).add(name)
    absent = await db.images.absent(project_id)
    return [
        position
        for position, path, labels in await db.images.labelled(project_id)
        if matcher.unsettled(labels, boxed.get(path, ()), absent.get(path, ()))
    ]


async def enter(db: Repositories, project_id: int, mode: Mode, paths: list[str]) -> int:
    """Work out which photos are in the mode. How many are."""
    if mode.kind == ModeKind.ALL:
        await db.images.set_mode(project_id, [])
        return (await lookups.project(db, project_id)).images
    if mode.kind == ModeKind.REVIEW:
        return await db.images.set_mode(project_id, await db.images.unsure(project_id))
    if mode.kind == ModeKind.MISSING:
        return await db.images.set_mode(project_id, await unsettled(db, project_id))
    if mode.kind == ModeKind.LABEL:
        paths = folders.select(await project_labels(db, project_id), mode.labels, mode.sources)
    places = {path: at for at, path, _ in await db.images.labelled(project_id)}
    return await db.images.set_mode(project_id, [places[p] for p in paths if p in places])

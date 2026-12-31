"""The API and the web app. No login: it is published on loopback only."""

import asyncio
import io
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import ValidationError
from shared.db import retry_db_call
from starlette.background import BackgroundTask

from src import annotation_files, coco, exporting, folders
from src.annotation_reader import Found, Reader, same_boxes
from src.clues import Matcher, added_in, with_added
from src.db.database import Database, Repositories
from src.models import (
    JOB_PARAMS,
    Annotations,
    Around,
    Box,
    Classes,
    Clues,
    DatasetFormat,
    Due,
    FileItem,
    FileReport,
    FileState,
    FileWork,
    Findings,
    Hints,
    ImageRecord,
    Job,
    JobStatus,
    JobUpdate,
    Mode,
    ModeKind,
    NewJob,
    NewMode,
    NewProject,
    Place,
    Priorities,
    Project,
    Refreshed,
    Saved,
    SaveTo,
    Saving,
    SimilarParams,
    Suggestions,
    Unread,
    Worker,
    same_box,
)
from src.settings import Settings
from src.tighten import Tightener

SCAN_KEPT_SECONDS = 300
# An idle worker asks for work every few seconds, and the timer that starts one
# looks for due jobs every minute.
WORKER_QUIET_SECONDS = 150
# How long files that couldn't be written are left before trying again.
WRITE_AGAIN_SECONDS = 300
FILES_AT_ONCE = 200


def _clamp[P: Place](box: P, width: int, height: int) -> P:
    x, y = min(box.x, width - 1), min(box.y, height - 1)
    return box.model_copy(
        update={
            "x": x,
            "y": y,
            "width": min(box.width, width - x),
            "height": min(box.height, height - y),
        }
    )


def _remembered(box: Box, before: list[Box]) -> Box:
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


def create_app(settings: Settings, database: Database) -> FastAPI:
    app = FastAPI(title="object-detector")
    excluded = [name.strip().strip("/") for name in settings.excluded_folders.split(",")]
    root = folders.Root(path=settings.images_root, excluded=tuple(filter(None, excluded)))

    tightener = Tightener(settings.sam_dir)

    @app.middleware("http")
    async def json_writes_only(request: Request, call_next):
        # Another site can post a form here without asking; it can't post JSON.
        content_type = request.headers.get("content-type", "")
        if request.method in ("POST", "PUT") and not content_type.startswith("application/json"):
            return JSONResponse({"detail": "send application/json"}, status_code=415)
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.exception_handler(folders.OutsideRoot)
    async def outside_root(_: Request, __: folders.OutsideRoot):
        return JSONResponse({"detail": "that folder is not available"}, status_code=400)

    @app.exception_handler(FileNotFoundError)
    @app.exception_handler(NotADirectoryError)
    async def missing(_: Request, __: OSError):
        return JSONResponse({"detail": "no such file or folder"}, status_code=404)

    @app.exception_handler(PermissionError)
    async def forbidden(_: Request, __: PermissionError):
        return JSONResponse({"detail": "no permission to read that folder"}, status_code=403)

    def chosen(path: str) -> str:
        # Walking every drive would take hours.
        if not path.strip("/."):
            raise HTTPException(422, "choose a folder first")
        return path

    scans: dict[str, tuple[float, folders.LabelScan]] = {}

    def scan(path: str) -> folders.LabelScan:
        """The last folder's labels are kept a while: ticking a source or starting
        the project need not read every file again."""
        found = scans.get(path)
        if not found or time.monotonic() - found[0] > SCAN_KEPT_SECONDS:
            result = folders.scan_labels(root, path)
            scans.clear()
            scans[path] = found = (time.monotonic(), result)
        return found[1]

    # Photos whose files couldn't be written, and when to try again.
    not_before: dict[int, float] = {}

    def waiting() -> set[int]:
        now = time.monotonic()
        for image_id in [i for i, at in not_before.items() if at <= now]:
            del not_before[image_id]
        return set(not_before)

    def start_saving(saving: Saving, to: SaveTo, folder: str, paths: list[str]) -> Saving:
        """The project's saving with this choice, if nothing is in its way. Reads
        the drive, so runs off the loop."""
        place = saving.place or annotation_files.place_of(folder, paths)
        outside = [p for p in paths if not Path(p).is_relative_to(place.photos)]
        if to.formats and outside:
            raise HTTPException(409, f"{outside[0]} is outside {place.photos}")
        for format in to.formats:
            if format in saving.made:
                continue
            if found := annotation_files.in_the_way(root, place, format):
                name = format.value.upper()
                raise HTTPException(
                    409,
                    f"{place.base} already has {' and '.join(found)}, which saving as "
                    f"{name} would replace. Move it away, or untick {name}.",
                )
        made = list(dict.fromkeys([*saving.made, *to.formats]))
        return saving.model_copy(update={"to": to, "place": place, "made": made})

    async def project(db: Repositories, project_id: int) -> Project:
        found = await db.projects.get(project_id)
        if not found:
            raise HTTPException(404, "no such project")
        return found

    reader = Reader(root)

    async def read_files(
        one: Project, format: DatasetFormat, images: list[ImageRecord]
    ) -> dict[int, Found]:
        return await asyncio.to_thread(reader.read, one.saving, format, one.classes, images)

    async def filled(one: Project, images: list[ImageRecord]) -> list[ImageRecord]:
        """The photos, with the boxes only files have read from there."""
        found: dict[int, Found] = {}
        for format in DatasetFormat:
            if kept := [i for i in images if i.kept_in == format]:
                found |= await read_files(one, format, kept)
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

    async def image(db: Repositories, project_id: int, position: int) -> ImageRecord:
        found = await db.images.get(project_id, position)
        if not found:
            raise HTTPException(404, "no such image")
        one = await project(db, project_id)
        [found] = await filled(one, [found])
        clues = Matcher(one.classes, one.class_hints).clues(found.labels)
        return found.model_copy(update={"clues": clues})

    async def labelled_photos(
        db: Repositories, project_id: int
    ) -> tuple[list[str], list[ImageRecord]]:
        """The classes and confirmed photos, to export."""
        one = await project(db, project_id)
        images = await filled(one, await db.images.of_project(project_id, done_only=True))
        return one.classes, images

    async def release(db: Repositories, reports: list[FileReport]) -> list[FileReport]:
        """Drop from the database the boxes just written, where the project keeps
        them only in files: once they have been read back and are the same. The
        reports, with those that weren't as not written."""
        written = {r.image_id: r for r in reports if r.written}
        by_project: dict[int, list[ImageRecord]] = {}
        for project_id, record in await db.images.by_ids(list(written)):
            if record.done and record.revision == written[record.id].revision:
                by_project.setdefault(project_id, []).append(record)
        failed: dict[int, str] = {}
        for project_id, images in by_project.items():
            one = await project(db, project_id)
            to = one.saving.to
            if to.db or not to.main:
                continue
            moving = [i for i in await filled(one, images) if i.kept_in != to.main and i.usable]
            found = await read_files(one, to.main, moving)
            for record in moving:
                there = found[record.id]
                if not there.error and same_boxes(record.boxes, there.boxes, record):
                    counts = Counter(b.class_name for b in record.boxes)
                    await db.images.keep_in_files(record, to.main, dict(counts))
                elif not written[record.id].error:
                    why = there.error or "its file has other boxes"
                    failed[record.id] = f"{why}, so they stay in the database for now"
        return [
            r.model_copy(update={"written": False, "error": failed[r.image_id]})
            if r.image_id in failed
            else r
            for r in reports
        ]

    async def sync(db: Repositories, before: Project) -> Saved:
        """Bring the files' boxes of confirmed photos into the database. Drafts are
        newer work, and photos with a change still to be written are too."""
        images = await db.images.of_project(before.id, done_only=True)
        created = updated = 0
        unread, unknown = [], set()
        for record, now in zip(images, await filled(before, images), strict=True):
            if not record.kept_in:
                continue
            if now.read_error:
                unread.append(Unread(position=now.position, path=now.path, error=now.read_error))
            else:
                created += await db.images.take_back(record, now.boxes)
        for format in DatasetFormat:
            kept = [i for i in images if i.kept_in == format]
            for there in (await read_files(before, format, kept)).values() if kept else []:
                unknown |= set(there.unknown)
        if main := before.saving.to.main:
            here = [i for i in images if not i.kept_in and i.revision and i.written >= i.revision]
            found = await read_files(before, main, here)
            for record in here:
                there = found[record.id]
                if not there.error and not same_boxes(record.boxes, there.boxes, record):
                    boxes = [_remembered(Box(**b.model_dump()), record.boxes) for b in there.boxes]
                    updated += await db.images.take_back(record, boxes)
        return Saved(
            project=await project(db, before.id),
            created=created,
            updated=updated,
            unread=unread,
            classes=sorted(unknown),
        )

    async def measured(db: Repositories, project_id: int, position: int) -> ImageRecord:
        """The image, with its size read from the file the first time."""
        record = await image(db, project_id, position)
        if record.width is None:
            path = folders.resolve(root, record.path)
            try:
                width, height = await asyncio.to_thread(folders.image_size, path)
            except FileNotFoundError:
                raise
            except OSError as error:
                raise HTTPException(422, "not a readable image") from error
            await db.images.set_size(record.id, width, height)
            record = record.model_copy(update={"width": width, "height": height})
        return record

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/folders")
    def browse(path: str = "") -> folders.Listing:
        return folders.listing(root, path)

    async def boxed(folder: str) -> list[tuple[str, str]]:
        async with database.transaction() as db:
            return await db.images.boxed(folder.strip("/"))

    async def labelled(path: str) -> folders.LabelScan:
        """What the folder's photos are labelled with: by the files beside them,
        and by the boxes drawn on them in any project."""
        found = await asyncio.to_thread(lambda: scan(chosen(path)))
        return folders.with_boxes(found, await boxed(path))

    @app.get("/api/folders/labels")
    async def labels(
        path: str = "", source: Annotated[list[str] | None, Query()] = None
    ) -> folders.LabelSummary:
        return folders.summarise(await labelled(path), source or [])

    @app.get("/api/folders/classes")
    async def folder_classes(path: str) -> list[tuple[str, int]]:
        """The folder's labels, with how many photos carry each."""
        return folders.summarise(await labelled(path), []).labels

    @app.get("/api/folders/images")
    async def folder_images(
        path: str, label: Annotated[list[str] | None, Query()] = None, limit: int = 200
    ) -> list[str]:
        """Images to pick examples from: one folder's, or every one carrying a label."""
        if label:
            return folders.select(await labelled(path), label, [])[:limit]
        return (await asyncio.to_thread(lambda: folders.images_in(root, chosen(path))))[:limit]

    @app.get("/api/thumbnail")
    def thumbnail(path: str) -> Response:
        try:
            with Image.open(folders.image_path(root, path)) as image:
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((240, 240))
                buffer = io.BytesIO()
                image.save(buffer, "JPEG", quality=80)
        except FileNotFoundError:
            raise
        except OSError as error:
            raise HTTPException(422, "not a readable image") from error
        return Response(buffer.getvalue(), media_type="image/jpeg")

    @app.get("/api/projects")
    @retry_db_call()
    async def projects() -> list[Project]:
        async with database.transaction() as db:
            return await db.projects.all()

    @app.post("/api/projects", status_code=201, response_model=Project)
    async def create(new: NewProject):
        found = await asyncio.to_thread(lambda: scan(chosen(new.folder)))
        async with database.transaction() as db:
            for other in await db.projects.all():
                if folders.same_dataset(root, other.folder, new.folder):
                    # Two would save different boxes for the same photos.
                    detail = f"{other.name} already has this folder's photos"
                    return JSONResponse({"detail": detail, "project": other.id}, status_code=409)
            if not found.images:
                raise HTTPException(422, "no images in that folder")
            photos = folders.by_label(found)
            saving = await asyncio.to_thread(
                start_saving, Saving(), new.save_to, new.folder, list(photos)
            )
            return await db.projects.create(
                new.name, new.folder, new.classes, photos, saving.naming(new.classes)
            )

    @app.get("/api/folders/place")
    async def place(path: str) -> dict:
        """Where a project of this folder would save files, and what is in the way."""

        def look() -> dict:
            where = annotation_files.place_of(path, list(scan(chosen(path)).images))
            there = {f: annotation_files.in_the_way(root, where, f) for f in DatasetFormat}
            return {**where.model_dump(), "in_the_way": there}

        return await asyncio.to_thread(look)

    @app.put("/api/projects/{project_id}/save-to")
    async def save_to(project_id: int, new: SaveTo) -> Saved:
        """Where the boxes are kept. Files already written stay when a format is
        unticked; ticking one writes everything done so far. Turning the database
        on reads the files' boxes into it; turned off, it drops those of confirmed
        photos as their files are written and checked."""
        async with database.transaction() as db:
            now = await project(db, project_id)
            for other in await db.projects.all() if new.formats else []:
                if other.id != project_id and folders.same_dataset(root, other.folder, now.folder):
                    raise HTTPException(
                        409, f"{other.name} has the same folder: delete one of them first"
                    )
            paths = await db.images.paths(project_id)
            saving = await asyncio.to_thread(start_saving, now.saving, new, now.folder, paths)
            await db.projects.set_saving(project_id, saving.naming(now.classes))
            old = now.saving.to
            done = Saved(project=now)
            if new.db and not old.db:
                done = await sync(db, now)
            # Synced ones as well: two formats may have been changed differently.
            if new.formats and (set(new.formats) != set(old.formats) or new.db != old.db):
                await db.images.rewrite(project_id)
                not_before.clear()
            return done.model_copy(update={"project": await project(db, project_id)})

    @app.post("/api/projects/{project_id}/sync")
    async def sync_again(project_id: int, _: dict) -> Saved:
        """Read those boxes that are still only in files, once what stopped it is
        put right."""
        async with database.transaction() as db:
            now = await project(db, project_id)
            if not now.saving.to.db:
                raise HTTPException(409, "the database is off for this project")
            return await sync(db, now)

    async def file_work(db: Repositories, one: Project, images: list[ImageRecord]) -> FileWork:
        photos = one.saving.place.photos
        # Photos YOLO would give one file. Windows drives ignore case.
        sharing: dict[str, list[str]] = {}
        for path in await db.images.paths(one.id):
            sharing.setdefault(annotation_files.yolo_name(path).casefold(), []).append(path)

        def problem(image: ImageRecord) -> str | None:
            if not Path(image.path).is_relative_to(photos):
                return f"it is outside {photos}, which the files are for"
            # Its boxes aren't known, and must not be written as none.
            return image.read_error

        def item(image: ImageRecord) -> FileItem:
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
                problem=problem(image),
                shares_name_with=other and annotation_files.name_in(one.saving.place, other),
            )

        return FileWork(
            project_id=one.id,
            place=one.saving.place,
            formats=one.saving.to.formats,
            names=one.saving.names,
            items=[item(image) for image in await filled(one, images)],
        )

    async def files_behind(db: Repositories, limit: int) -> list[FileWork]:
        work = []
        for one in await db.projects.all():
            if one.saving.to.formats and one.saving.place:
                if images := await db.images.behind(one.id, waiting(), limit):
                    work.append(await file_work(db, one, images))
        return work

    @app.get("/api/files/behind")
    @retry_db_call()
    async def behind() -> list[FileWork]:
        """What the worker is to write, a project at a time."""
        async with database.transaction() as db:
            return await files_behind(db, FILES_AT_ONCE)

    @app.put("/api/files/behind")
    async def written(reports: list[FileReport]) -> None:
        """How writing them went."""
        async with database.transaction() as db:
            for report in await release(db, reports):
                if not report.written:
                    not_before[report.image_id] = time.monotonic() + WRITE_AGAIN_SECONDS
                await db.images.report(
                    report.image_id, report.revision, report.written, report.error
                )

    async def project_labels(db: Repositories, project_id: int) -> folders.LabelScan:
        """What the project's photos are labelled with, by the files beside them as
        last read, and by the boxes drawn on them."""
        photos = await db.images.labelled(project_id)
        kept = {path: folders.by_source(labels) for _, path, labels in photos}
        stored = folders.LabelScan(images=kept, unreadable=0)
        return folders.with_boxes(stored, await db.images.boxed_in(project_id))

    async def unsettled(db: Repositories, project_id: int) -> list[int]:
        """Positions of the photos with a label that has no box yet."""
        one = await project(db, project_id)
        matcher = Matcher(one.classes, one.class_hints)
        boxed: dict[str, set[str]] = {}
        for path, name in await db.images.boxed_in(project_id):
            boxed.setdefault(path, set()).add(name)
        absent = await db.images.absent(project_id)
        return [
            position
            for position, path, labels in await db.images.labelled(project_id)
            if matcher.unsettled(labels, boxed.get(path, ()), absent.get(path, ()))
        ]

    @app.get("/api/projects/{project_id}/missing")
    @retry_db_call()
    async def missing_labels(project_id: int) -> dict[str, int]:
        """How many photos have a label without a box."""
        async with database.transaction() as db:
            return {"photos": len(await unsettled(db, project_id))}

    @app.put("/api/projects/{project_id}/images/{position}/clues")
    async def set_clues(project_id: int, position: int, new: Clues) -> ImageRecord:
        """What a person says is, or isn't, on the photo. Changes no box."""
        async with database.transaction() as db:
            record = await image(db, project_id, position)
            before = {*record.absent, *added_in(record.labels)}
            names = {*new.absent, *new.added}
            unknown = names - before - set((await project(db, project_id)).classes)
            if unknown:
                raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")
            labels = with_added(record.labels, new.added)
            await db.images.set_clues(record.id, labels, sorted(set(new.absent)))
            return await image(db, project_id, position)

    async def enter(db: Repositories, project_id: int, mode: Mode, paths: list[str]) -> int:
        """Work out which photos are in the mode. How many are."""
        if mode.kind == ModeKind.ALL:
            await db.images.set_mode(project_id, [])
            return (await project(db, project_id)).images
        if mode.kind == ModeKind.REVIEW:
            return await db.images.set_mode(project_id, await db.images.unsure(project_id))
        if mode.kind == ModeKind.MISSING:
            return await db.images.set_mode(project_id, await unsettled(db, project_id))
        if mode.kind == ModeKind.LABEL:
            paths = folders.select(await project_labels(db, project_id), mode.labels, mode.sources)
        places = {path: at for at, path, _ in await db.images.labelled(project_id)}
        return await db.images.set_mode(project_id, [places[p] for p in paths if p in places])

    @app.put("/api/projects/{project_id}/mode")
    async def set_mode(project_id: int, new: NewMode) -> Project:
        """Which photos to work through. Changes nothing on them."""
        async with database.transaction() as db:
            await project(db, project_id)
            if not await enter(db, project_id, new, new.paths):
                # The transaction is undone, so the mode stays as it was.
                raise HTTPException(422, "no photo of this project is in that")
            await db.projects.set_mode(project_id, new)
            return await project(db, project_id)

    @app.get("/api/projects/{project_id}/labels")
    async def labels_of_project(
        project_id: int, source: Annotated[list[str] | None, Query()] = None
    ) -> folders.LabelSummary:
        async with database.transaction() as db:
            await project(db, project_id)
            return folders.summarise(await project_labels(db, project_id), source or [])

    @app.post("/api/projects/{project_id}/refresh")
    async def refresh(project_id: int, _: dict) -> Refreshed:
        """Add the folder's new photos, and read its label files again."""
        async with database.transaction() as db:
            folder = (await project(db, project_id)).folder
        scans.clear()
        found = await asyncio.to_thread(lambda: scan(chosen(folder)))
        async with database.transaction() as db:
            added = await db.images.refresh(project_id, folders.by_label(found))
            now = await project(db, project_id)
            if now.mode.kind in (ModeKind.LABEL, ModeKind.MISSING):
                await enter(db, project_id, now.mode, [])
                now = await project(db, project_id)
            return Refreshed(
                project=now,
                added=added,
                missing=now.images - len(found.images),
                unreadable=found.unreadable,
            )

    @app.get("/api/projects/{project_id}")
    @retry_db_call()
    async def read(project_id: int) -> Project:
        async with database.transaction() as db:
            return await project(db, project_id)

    @app.delete("/api/projects/{project_id}", status_code=204)
    async def delete(project_id: int) -> None:
        async with database.transaction() as db:
            await project(db, project_id)
            await db.projects.delete(project_id)

    @app.put("/api/projects/{project_id}/classes")
    @retry_db_call()
    async def classes(project_id: int, new: Classes) -> Project:
        async with database.transaction() as db:
            await project(db, project_id)
            in_use = await db.projects.classes_in_use(project_id) - set(new.classes)
            if in_use:
                raise HTTPException(409, f"boxes still use: {', '.join(sorted(in_use))}")
            await db.projects.set_classes(project_id, new.classes)
            now = await project(db, project_id)
            await db.projects.set_saving(project_id, now.saving.naming(new.classes))
            return await project(db, project_id)

    @app.put("/api/projects/{project_id}/hints")
    async def hints(project_id: int, new: Hints) -> Project:
        """How to look for each class: its description and thresholds."""
        async with database.transaction() as db:
            unknown = set(new.hints) - set((await project(db, project_id)).classes)
            if unknown:
                raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")
            await db.projects.set_hints(project_id, new.hints)
            return await project(db, project_id)

    @app.get("/api/projects/{project_id}/images/{position}")
    @retry_db_call()
    async def read_image(project_id: int, position: int) -> ImageRecord:
        async with database.transaction() as db:
            return await measured(db, project_id, position)

    @app.get("/api/projects/{project_id}/images/{position}/around")
    @retry_db_call()
    async def around(project_id: int, position: int) -> Around:
        async with database.transaction() as db:
            await image(db, project_id, position)
            mode = (await project(db, project_id)).mode.kind
            return await db.images.around(project_id, position, mode)

    @app.get("/api/projects/{project_id}/images/{position}/file")
    @retry_db_call()
    async def image_file(project_id: int, position: int) -> FileResponse:
        async with database.transaction() as db:
            record = await image(db, project_id, position)
        path = folders.resolve(root, record.path)
        if not path.is_file():
            raise FileNotFoundError(path)
        return FileResponse(path)

    @app.get("/api/projects/{project_id}/images")
    @retry_db_call()
    async def all_images(project_id: int) -> list[ImageRecord]:
        """Every image with its boxes, for the worker."""
        async with database.transaction() as db:
            one = await project(db, project_id)
            return await filled(one, await db.images.of_project(project_id))

    @app.put("/api/projects/{project_id}/images/{position}/suggestions")
    @retry_db_call()
    async def suggest(project_id: int, position: int, suggestions: Suggestions) -> ImageRecord:
        """A model's boxes. Never replaces anything a person did."""
        async with database.transaction() as db:
            names = set((await project(db, project_id)).classes)
            record = await measured(db, project_id, position)
            if record.done or record.draft or any(not b.suggested for b in record.boxes):
                raise HTTPException(409, "already labelled")
            boxes = [
                _clamp(b, record.width, record.height).model_copy(update={"suggested": True})
                for b in suggestions.boxes
                if b.class_name in names
            ]
            await db.images.save(record.id, boxes, False)
            if suggestions.by:
                await db.images.set_suggested_by(record.id, suggestions.by)
            return record.model_copy(update={"boxes": boxes, "suggested_by": suggestions.by})

    @app.post("/api/projects/{project_id}/images/{position}/tighten")
    async def tighten(project_id: int, position: int, box: Box) -> Box:
        """The box fitted to what is in it. Nothing is saved."""
        if not tightener.available:
            raise HTTPException(503, "the tightening model is not installed")
        async with database.transaction() as db:
            record = await measured(db, project_id, position)
        source = folders.image_path(root, record.path)

        def run() -> Box:
            with Image.open(source) as opened:
                upright = ImageOps.exif_transpose(opened).convert("RGB")
            return tightener.tighten(upright, _clamp(box, record.width, record.height))

        found = await asyncio.to_thread(run)
        return _clamp(found, record.width, record.height)

    @app.put("/api/projects/{project_id}/images/{position}/scores")
    @retry_db_call()
    async def score(project_id: int, position: int, scored: Suggestions) -> ImageRecord:
        """A model's confidence in the boxes already there. Changes nothing else."""
        async with database.transaction() as db:
            record = await measured(db, project_id, position)
            if record.kept_in:
                return record  # files have no place for it
            boxes = []
            for box in record.boxes:
                found = next((b for b in scored.boxes if same_box(box, b)), None)
                if found and not box.reviewed:
                    box = box.model_copy(update={"score": found.score})
                boxes.append(box)
            await db.images.save(record.id, boxes, record.done)
            return record.model_copy(update={"boxes": boxes})

    @app.post("/api/projects/{project_id}/images/{position}/reviewed")
    @retry_db_call()
    async def reviewed(project_id: int, position: int, box: Box) -> ImageRecord:
        """A person has looked at this box and it stands."""
        async with database.transaction() as db:
            record = await measured(db, project_id, position)
            if record.kept_in:
                return record
            boxes = [
                b.model_copy(update={"reviewed": True}) if same_box(b, box) else b
                for b in record.boxes
            ]
            await db.images.save(record.id, boxes, record.done)
            return record.model_copy(update={"boxes": boxes})

    @app.put("/api/projects/{project_id}/images/{position}")
    @retry_db_call()
    async def save(project_id: int, position: int, annotations: Annotations) -> ImageRecord:
        async with database.transaction() as db:
            names = set((await project(db, project_id)).classes)
            record = await measured(db, project_id, position)
            if record.read_error:
                raise HTTPException(409, f"its boxes can't be read: {record.read_error}")
            unknown = {b.class_name for b in annotations.boxes} - names
            if unknown:
                raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")
            # A suggestion stays one until the person accepts it, and a photo
            # with any left isn't labelled: it is not trained on or exported.
            boxes = [_clamp(b, record.width, record.height) for b in annotations.boxes]
            boxes = [_remembered(b, record.boxes) for b in boxes]
            done = annotations.done and not any(b.suggested for b in boxes)
            await db.images.save(record.id, boxes, done)
            # Removing everything from a photo that was confirmed is a change to
            # confirm too; from one that never was, it leaves nothing.
            draft = not done and (record.confirmed or any(not b.suggested for b in boxes))
            await db.images.changed(record.id, draft, record.confirmed or done)
            not_before.pop(record.id, None)
            # A box a person has on it says more than "not there" did.
            there = {b.class_name for b in boxes if not b.suggested}
            if there & set(record.absent):
                absent = [name for name in record.absent if name not in there]
                await db.images.set_clues(record.id, record.labels, absent)
            await db.images.settle(record.id, boxes)
            return await image(db, project_id, position)

    @app.post("/api/projects/{project_id}/images/{position}/again")
    async def label_again(project_id: int, position: int, _: dict) -> ImageRecord:
        """Give up on boxes that can't be read: the photo is unlabelled again."""
        async with database.transaction() as db:
            record = await image(db, project_id, position)
            if not record.read_error:
                raise HTTPException(409, "its boxes can be read")
            await db.images.save(record.id, [], False)
            await db.images.changed(record.id, draft=False, confirmed=False)
            return await image(db, project_id, position)

    @app.put("/api/projects/{project_id}/images/{position}/findings")
    async def set_findings(project_id: int, position: int, new: Findings) -> ImageRecord:
        """What a model says a labelled photo doesn't have. Those a person dismissed
        before stay dismissed."""
        async with database.transaction() as db:
            names = set((await project(db, project_id)).classes)
            record = await measured(db, project_id, position)
            # It may have been labelled again since the model looked.
            found = [
                _clamp(f, record.width, record.height)
                for f in new.findings
                if record.usable and f.class_name in names and not f.settled(record.boxes)
            ]
            await db.images.set_findings(record.id, found)
            if new.by:
                await db.images.set_suggested_by(record.id, new.by)
            return await image(db, project_id, position)

    @app.post("/api/projects/{project_id}/images/{position}/findings/{finding_id}/dismissed")
    async def dismiss(project_id: int, position: int, finding_id: int, _: dict) -> ImageRecord:
        """A person looked: the labels are right."""
        async with database.transaction() as db:
            record = await image(db, project_id, position)
            if not await db.images.dismiss(record.id, finding_id):
                raise HTTPException(404, "no such finding")
            return await image(db, project_id, position)

    @app.get("/api/projects/{project_id}/next-unsure")
    @retry_db_call()
    async def next_unsure(project_id: int, after: int = -1) -> dict:
        async with database.transaction() as db:
            await project(db, project_id)
            return {"position": await db.images.next_unsure(project_id, after)}

    @app.get("/api/projects/{project_id}/next-unlabelled")
    @retry_db_call()
    async def next_unlabelled(project_id: int, after: int = -1) -> dict[str, int | None]:
        async with database.transaction() as db:
            mode = (await project(db, project_id)).mode.kind
            return {"position": await db.images.next_unlabelled(project_id, after, mode)}

    @app.put("/api/projects/{project_id}/priorities")
    async def priorities(project_id: int, new: Priorities) -> Project:
        """The order to label photos in; none at all goes back to the folder's."""
        async with database.transaction() as db:
            await project(db, project_id)
            await db.images.set_priorities(project_id, new.positions)
            return await project(db, project_id)

    @app.get("/api/projects/{project_id}/export")
    @retry_db_call()
    async def export(project_id: int) -> JSONResponse:
        async with database.transaction() as db:
            classes_, images = await labelled_photos(db, project_id)
        return JSONResponse(
            coco.export(classes_, images),
            headers={
                "content-disposition": f'attachment; filename="project-{project_id}-coco.json"'
            },
        )

    @app.get("/api/projects/{project_id}/dataset")
    @retry_db_call()
    async def dataset(project_id: int, format: DatasetFormat) -> FileResponse:
        async with database.transaction() as db:
            classes_, images = await labelled_photos(db, project_id)
        if not images:
            raise HTTPException(422, "nothing is labelled yet")
        if not any(i.usable for i in images):
            raise HTTPException(422, f"no boxes can be read: {images[0].read_error}")
        handle, name = tempfile.mkstemp(suffix=".zip")
        os.close(handle)
        target = Path(name)
        try:
            await asyncio.to_thread(exporting.write, root, target, format, classes_, images)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return FileResponse(
            target,
            media_type="application/zip",
            filename=f"project-{project_id}-{format}.zip",
            background=BackgroundTask(target.unlink, missing_ok=True),
        )

    @app.post("/api/jobs", status_code=201)
    async def add_job(new: NewJob) -> Job:
        try:
            params = JOB_PARAMS[new.kind].model_validate(new.params)
        except ValidationError as error:
            raise HTTPException(422, str(error)) from error
        if isinstance(params, SimilarParams):
            folders.resolve(root, chosen(params.folder))
            for example in params.examples:
                folders.image_path(root, example)
        async with database.transaction() as db:
            if project_id := getattr(params, "project_id", None):
                await project(db, project_id)
            if isinstance(params, SimilarParams):
                boxes = await db.images.boxes_on(params.examples, params.classes)
                for owner, record in await db.images.in_files_on(params.examples):
                    [record] = await filled(await project(db, owner), [record])
                    for box in record.boxes:
                        where = (box.x, box.y, box.width, box.height)
                        if not params.classes or box.class_name in params.classes:
                            if where not in boxes.setdefault(record.path, []):
                                boxes[record.path].append(where)
                params = params.model_copy(update={"example_boxes": boxes})
            return await db.jobs.create(new.kind, params.model_dump(mode="json"))

    @app.get("/api/jobs")
    @retry_db_call()
    async def jobs() -> list[Job]:
        async with database.transaction() as db:
            return await db.jobs.newest()

    worker_seen: float | None = None

    @app.get("/api/worker")
    @retry_db_call()
    async def worker() -> Worker:
        async with database.transaction() as db:
            # A busy worker doesn't ask for work: its job says it is there.
            busy = any(j.status == JobStatus.RUNNING for j in await db.jobs.newest())
        asked = worker_seen is not None and time.monotonic() - worker_seen < WORKER_QUIET_SECONDS
        return Worker(running=busy or asked)

    @app.post("/api/jobs/claim")
    async def claim(_: dict) -> Job | None:
        nonlocal worker_seen
        worker_seen = time.monotonic()
        async with database.transaction() as db:
            return await db.jobs.claim()

    async def found_job(db: Repositories, job_id: int) -> Job:
        found = await db.jobs.get(job_id)
        if not found:
            raise HTTPException(404, "no such job")
        return found

    @app.get("/api/jobs/due")
    @retry_db_call()
    async def due() -> Due:
        """What the worker's timer asks before starting one."""
        nonlocal worker_seen
        worker_seen = time.monotonic()
        async with database.transaction() as db:
            # Files to write are work for it too.
            return Due(due=await db.jobs.due() + bool(await files_behind(db, 1)))

    @app.get("/api/jobs/{job_id}")
    @retry_db_call()
    async def job(job_id: int) -> Job:
        async with database.transaction() as db:
            return await found_job(db, job_id)

    @app.post("/api/jobs/{job_id}/cancel")
    async def cancel_job(job_id: int, _: dict) -> Job:
        async with database.transaction() as db:
            await found_job(db, job_id)
            if not await db.jobs.cancel(job_id):
                raise HTTPException(409, "that job has already finished")
        async with database.transaction() as db:
            return await found_job(db, job_id)

    @app.put("/api/jobs/{job_id}")
    @retry_db_call()
    async def change_job(job_id: int, update: JobUpdate) -> Job:
        async with database.transaction() as db:
            await found_job(db, job_id)
            await db.jobs.update(job_id, update)
        async with database.transaction() as db:
            return await found_job(db, job_id)

    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app

"""The API and the web app. No login: it is published on loopback only."""

import asyncio
import io
import os
import tempfile
import time
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import ValidationError
from starlette.background import BackgroundTask

from src import coco, exporting, folders
from src.db.database import Database, Repositories
from src.models import (
    JOB_PARAMS,
    Annotations,
    Box,
    Classes,
    DatasetFormat,
    ImageRecord,
    Job,
    JobUpdate,
    NewJob,
    NewProject,
    Project,
    SimilarParams,
    Suggestions,
)
from src.settings import Settings

SCAN_KEPT_SECONDS = 300


def _clamp(box: Box, width: int, height: int) -> Box:
    x, y = min(box.x, width - 1), min(box.y, height - 1)
    return box.model_copy(
        update={
            "x": x,
            "y": y,
            "width": min(box.width, width - x),
            "height": min(box.height, height - y),
        }
    )


def create_app(settings: Settings, database: Database) -> FastAPI:
    app = FastAPI(title="object-detector")
    excluded = [name.strip().strip("/") for name in settings.excluded_folders.split(",")]
    root = folders.Root(path=settings.images_root, excluded=tuple(filter(None, excluded)))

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

    async def project(db: Repositories, project_id: int) -> Project:
        found = await db.projects.get(project_id)
        if not found:
            raise HTTPException(404, "no such project")
        return found

    async def image(db: Repositories, project_id: int, position: int) -> ImageRecord:
        found = await db.images.get(project_id, position)
        if not found:
            raise HTTPException(404, "no such image")
        return found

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

    @app.get("/api/folders/labels")
    def labels(
        path: str = "", source: Annotated[list[str] | None, Query()] = None
    ) -> folders.LabelSummary:
        return folders.summarise(scan(chosen(path)), source or [])

    @app.get("/api/folders/images")
    def folder_images(
        path: str, label: Annotated[list[str] | None, Query()] = None, limit: int = 200
    ) -> list[str]:
        """Images to pick examples from: one folder's, or every one carrying a label."""
        if label:
            return folders.select(scan(chosen(path)), label, [])[:limit]
        return folders.images_in(root, chosen(path))[:limit]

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
    async def projects() -> list[Project]:
        async with database.transaction() as db:
            return await db.projects.all()

    def paths_for(new: NewProject) -> list[str]:
        """Which photos a new project gets; reads the drive, so runs off the loop."""
        if new.paths is not None:
            base = root.path.resolve()
            return [
                folders.image_path(root, p).relative_to(base).as_posix()
                for p in dict.fromkeys(new.paths)
            ]
        if new.filter:
            chosen(new.folder)
            return folders.select(scan(new.folder), new.filter.labels, new.filter.sources)
        return folders.images_under(root, chosen(new.folder))

    @app.post("/api/projects", status_code=201)
    async def create(new: NewProject) -> Project:
        paths = await asyncio.to_thread(paths_for, new)
        if not paths:
            raise HTTPException(422, "no images match")
        async with database.transaction() as db:
            return await db.projects.create(new.name, new.folder, new.classes, paths)

    @app.get("/api/projects/{project_id}")
    async def read(project_id: int) -> Project:
        async with database.transaction() as db:
            return await project(db, project_id)

    @app.delete("/api/projects/{project_id}", status_code=204)
    async def delete(project_id: int) -> None:
        async with database.transaction() as db:
            await project(db, project_id)
            await db.projects.delete(project_id)

    @app.put("/api/projects/{project_id}/classes")
    async def classes(project_id: int, new: Classes) -> Project:
        async with database.transaction() as db:
            await project(db, project_id)
            in_use = await db.projects.classes_in_use(project_id) - set(new.classes)
            if in_use:
                raise HTTPException(409, f"boxes still use: {', '.join(sorted(in_use))}")
            await db.projects.set_classes(project_id, new.classes)
            return await project(db, project_id)

    @app.get("/api/projects/{project_id}/images/{position}")
    async def read_image(project_id: int, position: int) -> ImageRecord:
        async with database.transaction() as db:
            return await measured(db, project_id, position)

    @app.get("/api/projects/{project_id}/images/{position}/file")
    async def image_file(project_id: int, position: int) -> FileResponse:
        async with database.transaction() as db:
            record = await image(db, project_id, position)
        path = folders.resolve(root, record.path)
        if not path.is_file():
            raise FileNotFoundError(path)
        return FileResponse(path)

    @app.get("/api/projects/{project_id}/images")
    async def all_images(project_id: int) -> list[ImageRecord]:
        """Every image with its boxes, for the worker."""
        async with database.transaction() as db:
            await project(db, project_id)
            return await db.images.of_project(project_id)

    @app.put("/api/projects/{project_id}/images/{position}/suggestions")
    async def suggest(project_id: int, position: int, suggestions: Suggestions) -> ImageRecord:
        """A model's boxes. Never replaces anything a person did."""
        async with database.transaction() as db:
            names = set((await project(db, project_id)).classes)
            record = await measured(db, project_id, position)
            if record.done or any(not b.suggested for b in record.boxes):
                raise HTTPException(409, "already labelled")
            boxes = [
                _clamp(b, record.width, record.height).model_copy(update={"suggested": True})
                for b in suggestions.boxes
                if b.class_name in names
            ]
            await db.images.save(record.id, boxes, False)
            return record.model_copy(update={"boxes": boxes})

    @app.put("/api/projects/{project_id}/images/{position}")
    async def save(project_id: int, position: int, annotations: Annotations) -> ImageRecord:
        async with database.transaction() as db:
            names = set((await project(db, project_id)).classes)
            record = await measured(db, project_id, position)
            unknown = {b.class_name for b in annotations.boxes} - names
            if unknown:
                raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")
            # What a person saves is theirs, whoever first drew it.
            boxes = [
                _clamp(b, record.width, record.height).model_copy(update={"suggested": False})
                for b in annotations.boxes
            ]
            await db.images.save(record.id, boxes, annotations.done)
            return record.model_copy(update={"boxes": boxes, "done": annotations.done})

    @app.get("/api/projects/{project_id}/next-unlabelled")
    async def next_unlabelled(project_id: int, after: int = -1) -> dict[str, int | None]:
        async with database.transaction() as db:
            await project(db, project_id)
            return {"position": await db.images.next_unlabelled(project_id, after)}

    @app.get("/api/projects/{project_id}/export")
    async def export(project_id: int) -> JSONResponse:
        async with database.transaction() as db:
            classes_ = (await project(db, project_id)).classes
            images = await db.images.of_project(project_id, done_only=True)
        return JSONResponse(
            coco.export(classes_, images),
            headers={
                "content-disposition": f'attachment; filename="project-{project_id}-coco.json"'
            },
        )

    @app.get("/api/projects/{project_id}/dataset")
    async def dataset(project_id: int, format: DatasetFormat) -> FileResponse:
        async with database.transaction() as db:
            classes_ = (await project(db, project_id)).classes
            images = await db.images.of_project(project_id, done_only=True)
        if not images:
            raise HTTPException(422, "nothing is labelled yet")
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
            return await db.jobs.create(new.kind, params.model_dump(mode="json"))

    @app.get("/api/jobs")
    async def jobs() -> list[Job]:
        async with database.transaction() as db:
            return await db.jobs.newest()

    @app.post("/api/jobs/claim")
    async def claim(_: dict) -> Job | None:
        async with database.transaction() as db:
            return await db.jobs.claim()

    async def found_job(db: Repositories, job_id: int) -> Job:
        found = await db.jobs.get(job_id)
        if not found:
            raise HTTPException(404, "no such job")
        return found

    @app.get("/api/jobs/{job_id}")
    async def job(job_id: int) -> Job:
        async with database.transaction() as db:
            return await found_job(db, job_id)

    @app.put("/api/jobs/{job_id}")
    async def change_job(job_id: int, update: JobUpdate) -> Job:
        async with database.transaction() as db:
            await found_job(db, job_id)
            await db.jobs.update(job_id, update)
        async with database.transaction() as db:
            return await found_job(db, job_id)

    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app

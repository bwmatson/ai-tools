"""The API and the web app. No login: it is published on loopback only."""

import io
import time
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import ValidationError

from src import coco, folders
from src.models import (
    JOB_PARAMS,
    Annotations,
    Box,
    Classes,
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
from src.store import Store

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


def create_app(settings: Settings, store: Store) -> FastAPI:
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

    def project(project_id: int) -> Project:
        found = store.get_project(project_id)
        if not found:
            raise HTTPException(404, "no such project")
        return found

    def image(project_id: int, position: int) -> ImageRecord:
        found = store.get_image(project_id, position)
        if not found:
            raise HTTPException(404, "no such image")
        return found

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
    def projects() -> list[Project]:
        return store.list_projects()

    @app.post("/api/projects", status_code=201)
    def create(new: NewProject) -> Project:
        if new.paths is not None:
            base = root.path.resolve()
            paths = [
                folders.image_path(root, p).relative_to(base).as_posix()
                for p in dict.fromkeys(new.paths)
            ]
        elif new.filter:
            chosen(new.folder)
            found = scan(new.folder)
            paths = folders.select(found, new.filter.labels, new.filter.sources)
        else:
            paths = folders.images_under(root, chosen(new.folder))
        if not paths:
            raise HTTPException(422, "no images match")
        return store.create_project(new.name, new.folder, new.classes, paths)

    @app.get("/api/projects/{project_id}")
    def read(project_id: int) -> Project:
        return project(project_id)

    @app.delete("/api/projects/{project_id}", status_code=204)
    def delete(project_id: int) -> None:
        project(project_id)
        store.delete_project(project_id)

    @app.put("/api/projects/{project_id}/classes")
    def classes(project_id: int, new: Classes) -> Project:
        project(project_id)
        missing_classes = store.classes_in_use(project_id) - set(new.classes)
        if missing_classes:
            raise HTTPException(409, f"boxes still use: {', '.join(sorted(missing_classes))}")
        store.set_classes(project_id, new.classes)
        return project(project_id)

    @app.get("/api/projects/{project_id}/images/{position}")
    def read_image(project_id: int, position: int) -> ImageRecord:
        record = image(project_id, position)
        if record.width is None:
            path = folders.resolve(root, record.path)
            try:
                width, height = folders.image_size(path)
            except FileNotFoundError:
                raise
            except OSError as error:
                raise HTTPException(422, "not a readable image") from error
            store.set_image_size(record.id, width, height)
            record = record.model_copy(update={"width": width, "height": height})
        return record

    @app.get("/api/projects/{project_id}/images/{position}/file")
    def image_file(project_id: int, position: int) -> FileResponse:
        path = folders.resolve(root, image(project_id, position).path)
        if not path.is_file():
            raise FileNotFoundError(path)
        return FileResponse(path)

    @app.get("/api/projects/{project_id}/images")
    def all_images(project_id: int) -> list[ImageRecord]:
        """Every image with its boxes, for the worker."""
        project(project_id)
        return store.all_images(project_id)

    @app.put("/api/projects/{project_id}/images/{position}/suggestions")
    def suggest(project_id: int, position: int, suggestions: Suggestions) -> ImageRecord:
        """A model's boxes. Never replaces anything a person did."""
        names = set(project(project_id).classes)
        record = read_image(project_id, position)
        if record.done or any(not b.suggested for b in record.boxes):
            raise HTTPException(409, "already labelled")
        boxes = [
            _clamp(b, record.width, record.height).model_copy(update={"suggested": True})
            for b in suggestions.boxes
            if b.class_name in names
        ]
        store.save(record.id, boxes, False)
        return record.model_copy(update={"boxes": boxes})

    @app.put("/api/projects/{project_id}/images/{position}")
    def save(project_id: int, position: int, annotations: Annotations) -> ImageRecord:
        names = set(project(project_id).classes)
        record = read_image(project_id, position)
        unknown = {b.class_name for b in annotations.boxes} - names
        if unknown:
            raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")
        # What a person saves is theirs, whoever first drew it.
        boxes = [
            _clamp(b, record.width, record.height).model_copy(update={"suggested": False})
            for b in annotations.boxes
        ]
        store.save(record.id, boxes, annotations.done)
        return record.model_copy(update={"boxes": boxes, "done": annotations.done})

    @app.get("/api/projects/{project_id}/next-unlabelled")
    def next_unlabelled(project_id: int, after: int = -1) -> dict[str, int | None]:
        project(project_id)
        return {"position": store.next_unlabelled(project_id, after)}

    @app.get("/api/projects/{project_id}/export")
    def export(project_id: int) -> JSONResponse:
        classes_ = project(project_id).classes
        return JSONResponse(
            coco.export(classes_, store.done_images(project_id)),
            headers={
                "content-disposition": f'attachment; filename="project-{project_id}-coco.json"'
            },
        )

    @app.post("/api/jobs", status_code=201)
    def add_job(new: NewJob) -> Job:
        try:
            params = JOB_PARAMS[new.kind].model_validate(new.params)
        except ValidationError as error:
            raise HTTPException(422, str(error)) from error
        if project_id := getattr(params, "project_id", None):
            project(project_id)
        if isinstance(params, SimilarParams):
            folders.resolve(root, chosen(params.folder))
            for example in params.examples:
                folders.image_path(root, example)
        return store.create_job(new.kind, params.model_dump(mode="json"))

    @app.get("/api/jobs")
    def jobs() -> list[Job]:
        return store.list_jobs()

    @app.post("/api/jobs/claim")
    def claim(_: dict) -> Job | None:
        return store.claim_job()

    @app.get("/api/jobs/{job_id}")
    def job(job_id: int) -> Job:
        found = store.get_job(job_id)
        if not found:
            raise HTTPException(404, "no such job")
        return found

    @app.put("/api/jobs/{job_id}")
    def change_job(job_id: int, update: JobUpdate) -> Job:
        job(job_id)
        store.update_job(job_id, update)
        return job(job_id)

    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app

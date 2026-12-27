"""The API and the web app. No login: it is published on loopback only."""

import time
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src import coco, folders
from src.models import Annotations, Box, Classes, ImageRecord, NewProject, Project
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

    @app.get("/api/projects")
    def projects() -> list[Project]:
        return store.list_projects()

    @app.post("/api/projects", status_code=201)
    def create(new: NewProject) -> Project:
        chosen(new.folder)
        if new.filter:
            found = scan(new.folder)
            paths = folders.select(found, new.filter.labels, new.filter.sources)
        else:
            paths = folders.images_under(root, new.folder)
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

    @app.put("/api/projects/{project_id}/images/{position}")
    def save(project_id: int, position: int, annotations: Annotations) -> ImageRecord:
        names = set(project(project_id).classes)
        record = read_image(project_id, position)
        unknown = {b.class_name for b in annotations.boxes} - names
        if unknown:
            raise HTTPException(422, f"unknown class: {', '.join(sorted(unknown))}")
        boxes = [_clamp(b, record.width, record.height) for b in annotations.boxes]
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

    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app

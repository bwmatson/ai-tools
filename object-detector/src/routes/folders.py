"""Browsing the images folder, before there is a project."""

import asyncio
import io
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from PIL import Image, ImageOps

from src import folders
from src.routes import labelled
from src.routes.state import State

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/api/folders")
def browse(state: State, path: str = "") -> folders.Listing:
    return folders.listing(state.root, path)


@router.get("/api/folders/labels")
async def labels(
    state: State, path: str = "", source: Annotated[list[str] | None, Query()] = None
) -> folders.LabelSummary:
    return folders.summarise(await labelled.labelled(state, path), source or [])


@router.get("/api/folders/classes")
async def folder_classes(state: State, path: str) -> list[tuple[str, int]]:
    """The folder's labels, with how many photos carry each."""
    return folders.summarise(await labelled.labelled(state, path), []).labels


@router.get("/api/folders/images")
async def folder_images(
    state: State,
    path: str,
    label: Annotated[list[str] | None, Query()] = None,
    limit: int = 200,
) -> list[str]:
    """Images to pick examples from: one folder's, or every one carrying a label."""
    if label:
        return folders.select(await labelled.labelled(state, path), label, [])[:limit]
    found = await asyncio.to_thread(lambda: folders.images_in(state.root, labelled.chosen(path)))
    return found[:limit]


@router.get("/api/thumbnail")
def thumbnail(state: State, path: str) -> Response:
    try:
        with Image.open(folders.image_path(state.root, path)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((240, 240))
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=80)
    except FileNotFoundError:
        raise
    except OSError as error:
        raise HTTPException(422, "not a readable image") from error
    return Response(buffer.getvalue(), media_type="image/jpeg")

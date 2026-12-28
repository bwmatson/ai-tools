"""Ranking a folder's photos by how much they look like some examples (DINOv2)."""

import logging
from collections.abc import Callable
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
from PIL import Image, ImageOps

from src import folders

MODEL = "facebook/dinov2-base"
BATCH = 32
logger = logging.getLogger(__name__)

Embed = Callable[[list[Path]], list[list[float]]]


def open_upright(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def dinov2() -> Embed:
    embed = dinov2_images()
    return lambda paths: embed([open_upright(p) for p in paths])


def dinov2_images() -> Callable[[list[Image.Image]], list[list[float]]]:
    import torch
    from transformers import AutoImageProcessor, AutoModel

    processor = AutoImageProcessor.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL).to("cuda").eval()

    def embed(images: list[Image.Image]) -> list[list[float]]:
        inputs = processor(images=images, return_tensors="pt").to("cuda")
        with torch.no_grad():
            vectors = model(**inputs).last_hidden_state[:, 0]
        return torch.nn.functional.normalize(vectors, dim=-1).cpu().tolist()

    return embed


class Cache:
    """One vector per photo, kept in the dataset beside it, in
    `.embeddings/<model>/<photo name>.npz`; recomputed when the photo changes."""

    def __init__(self, root: folders.Root, model: str = MODEL) -> None:
        self.base = root.path.resolve()
        self.model = model.split("/")[-1]

    def file(self, key: str) -> Path:
        photo = self.base / key
        return photo.parent / ".embeddings" / self.model / f"{photo.name}.npz"

    def get(self, key: str, stamp: str) -> list[float] | None:
        try:
            with np.load(self.file(key)) as kept:
                return kept["vector"].tolist() if str(kept["stamp"]) == stamp else None
        except (OSError, ValueError, KeyError, BadZipFile):
            return None

    def put(self, key: str, stamp: str, vector: list[float]) -> None:
        """A folder that can't be written to only means computing it again."""
        path = self.file(key)
        partial = path.with_suffix(".partial")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with partial.open("wb") as out:
                np.savez(out, vector=np.asarray(vector, dtype=np.float32), stamp=stamp)
            partial.replace(path)
        except OSError as error:
            logger.warning("not keeping the embedding of %s: %s", key, error)


def vectors(
    root: folders.Root,
    paths: list[str],
    cache: Cache,
    embed: Embed,
    looked: Callable[[int, int], None] | None = None,
) -> dict:
    found: dict[str, list[float]] = {}
    missing: list[tuple[str, str, Path]] = []
    for relative in paths:
        try:
            path = folders.image_path(root, relative)
            stat = path.stat()
        except (OSError, folders.OutsideRoot):
            continue
        stamp = f"{stat.st_mtime_ns}:{stat.st_size}"
        if (vector := cache.get(relative, stamp)) is None:
            missing.append((relative, stamp, path))
        else:
            found[relative] = vector
    for start in range(0, len(missing), BATCH):
        batch = missing[start : start + BATCH]
        try:
            results = embed([path for _, _, path in batch])
        except OSError:  # one unreadable file must not lose the batch
            results = []
            for item in list(batch):
                try:
                    results.append(embed([item[2]])[0])
                except OSError:
                    batch.remove(item)
        for (relative, stamp, _), vector in zip(batch, results, strict=True):
            cache.put(relative, stamp, vector)
            found[relative] = vector
        if looked:
            looked(min(start + BATCH, len(missing)), len(missing))
    return found


def rank(
    root: folders.Root,
    folder: str,
    examples: list[str],
    limit: int,
    cache: Cache,
    embed: Embed,
    looked: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """The folder's images, most like any example first. Examples are left out."""
    wanted = vectors(root, examples, cache, embed)
    if not wanted:
        raise ValueError("none of the examples could be read")
    candidates = [p for p in folders.images_under(root, folder) if p not in set(examples)]
    scored = [
        (max(sum(a * b for a, b in zip(vector, w, strict=True)) for w in wanted.values()), path)
        for path, vector in vectors(root, candidates, cache, embed, looked).items()
    ]
    return [{"path": p, "score": round(s, 4)} for s, p in sorted(scored, reverse=True)[:limit]]

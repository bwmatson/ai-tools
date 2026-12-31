"""Ranking a folder's photos by how much they look like some examples (DINO)."""

import logging
from collections.abc import Callable
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
from PIL import Image, ImageOps

from src import folders

BATCH = 32
logger = logging.getLogger(__name__)

Embed = Callable[[list[Path]], list[list[float]]]


def open_upright(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def by_path(embed: Callable[[list[Image.Image]], list[list[float]]]) -> Embed:
    return lambda paths: embed([open_upright(p) for p in paths])


class Cache:
    """One vector per photo, kept in the dataset beside it, in
    `.embeddings/<model>/<photo name>.npz`; recomputed when the photo changes.
    `model` is the `key` of what computes them, so two models' are never mixed."""

    def __init__(self, root: folders.Root, model: str) -> None:
        self.base = root.path.resolve()
        self.model = model

    def file(self, key: str) -> Path:
        photo = self.base / key
        return photo.parent / ".embeddings" / self.model / f"{photo.name}.npz"

    def load(self, key: str, stamp: str) -> dict[str, np.ndarray] | None:
        try:
            with np.load(self.file(key)) as kept:
                if str(kept["stamp"]) != stamp:
                    return None
                return {name: kept[name] for name in kept.files if name != "stamp"}
        except (OSError, ValueError, KeyError, BadZipFile):
            return None

    def save(self, key: str, stamp: str, **arrays: np.ndarray) -> None:
        """A folder that can't be written to only means computing it again."""
        path = self.file(key)
        partial = path.with_suffix(".partial")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with partial.open("wb") as out:
                np.savez(out, stamp=stamp, **arrays)
            partial.replace(path)
        except OSError as error:
            logger.warning("not keeping the embedding of %s: %s", key, error)

    def get(self, key: str, stamp: str) -> list[float] | None:
        kept = self.load(key, stamp)
        return kept["vector"].tolist() if kept and "vector" in kept else None

    def put(self, key: str, stamp: str, vector: list[float]) -> None:
        self.save(key, stamp, vector=np.asarray(vector, dtype=np.float32))


def stamp_of(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


# A photo still to embed: its path relative to the root, its stamp, and its file.
Missing = tuple[str, str, Path]


def _kept(
    root: folders.Root, paths: list[str], cache: Cache
) -> tuple[dict[str, list[float]], list[Missing]]:
    """The vectors kept already, and the readable photos without one."""
    found: dict[str, list[float]] = {}
    missing: list[Missing] = []
    for relative in paths:
        try:
            path = folders.image_path(root, relative)
            stamp = stamp_of(path)
        except (OSError, folders.OutsideRoot):
            continue
        if (vector := cache.get(relative, stamp)) is None:
            missing.append((relative, stamp, path))
        else:
            found[relative] = vector
    return found, missing


def _embed_batch(batch: list[Missing], embed: Embed) -> list[tuple[Missing, list[float]]]:
    """Each photo of the batch that could be embedded, with its vector."""
    try:
        results = embed([path for _, _, path in batch])
    except OSError:  # one unreadable file must not lose the batch
        return _embed_singly(batch, embed)
    return list(zip(batch, results, strict=True))


def _embed_singly(batch: list[Missing], embed: Embed) -> list[tuple[Missing, list[float]]]:
    done = []
    for item in batch:
        try:
            done.append((item, embed([item[2]])[0]))
        except OSError:
            continue
    return done


def vectors(
    root: folders.Root,
    paths: list[str],
    cache: Cache,
    embed: Embed,
    looked: Callable[[int, int], None] | None = None,
) -> dict:
    found, missing = _kept(root, paths, cache)
    for start in range(0, len(missing), BATCH):
        for (relative, stamp, _), vector in _embed_batch(missing[start : start + BATCH], embed):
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
    skip: tuple[str, ...] = (),
) -> list[dict]:
    """The folder's images, most like any example first. Examples are left out."""
    wanted = vectors(root, examples, cache, embed)
    if not wanted:
        raise ValueError("none of the examples could be read")
    candidates = [p for p in folders.images_under(root, folder) if p not in {*examples, *skip}]
    scored = [
        (max(sum(a * b for a, b in zip(vector, w, strict=True)) for w in wanted.values()), path)
        for path, vector in vectors(root, candidates, cache, embed, looked).items()
    ]
    return [{"path": p, "score": round(s, 4)} for s, p in sorted(scored, reverse=True)[:limit]]

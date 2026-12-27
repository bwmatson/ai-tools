"""Ranking a folder's photos by how much they look like some examples (DINOv2)."""

import sqlite3
from array import array
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from src import folders
from src.ml.examples import open_upright

MODEL = "facebook/dinov2-base"
BATCH = 32

Embed = Callable[[list[Path]], list[list[float]]]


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
    """One vector per file, recomputed when the file changes."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "create table if not exists vectors (key text primary key, stamp text, data blob)"
        )

    def get(self, key: str, stamp: str) -> list[float] | None:
        row = self.db.execute(
            "select data from vectors where key = ? and stamp = ?", (key, stamp)
        ).fetchone()
        return array("f", row[0]).tolist() if row else None

    def put(self, key: str, stamp: str, vector: list[float]) -> None:
        self.db.execute(
            "insert or replace into vectors values (?, ?, ?)",
            (key, stamp, array("f", vector).tobytes()),
        )
        self.db.commit()


def vectors(root: folders.Root, paths: list[str], cache: Cache, embed: Embed) -> dict:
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
        print(f"looked at {min(start + BATCH, len(missing))} of {len(missing)} new images")
    return found


def rank(
    root: folders.Root, folder: str, examples: list[str], limit: int, cache: Cache, embed: Embed
) -> list[dict]:
    """The folder's images, most like any example first. Examples are left out."""
    wanted = vectors(root, examples, cache, embed)
    if not wanted:
        raise ValueError("none of the examples could be read")
    candidates = [p for p in folders.images_under(root, folder) if p not in set(examples)]
    scored = [
        (max(sum(a * b for a, b in zip(vector, w, strict=True)) for w in wanted.values()), path)
        for path, vector in vectors(root, candidates, cache, embed).items()
    ]
    return [{"path": p, "score": round(s, 4)} for s, p in sorted(scored, reverse=True)[:limit]]

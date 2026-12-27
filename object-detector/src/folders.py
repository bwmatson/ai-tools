"""Reading the images root: folders, photos and their label files."""

import os
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from PIL import Image
from pydantic import BaseModel

from src import sidecars

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
EXIF_ORIENTATION = 0x0112


class OutsideRoot(ValueError):
    pass


def resolve(root: Path, relative: str) -> Path:
    """`relative` under `root`; refuses anything that leads out of it."""
    base = root.resolve()
    target = (base / relative).resolve()
    if not target.is_relative_to(base):
        raise OutsideRoot(relative)
    return target


def is_image(name: str) -> bool:
    return Path(name).suffix.lower() in IMAGE_EXTENSIONS


class Listing(BaseModel):
    path: str
    folders: list[str]
    images: int


def listing(root: Path, relative: str) -> Listing:
    with os.scandir(resolve(root, relative)) as entries:
        folders, images = [], 0
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                folders.append(entry.name)
            elif is_image(entry.name):
                images += 1
    return Listing(path=relative, folders=sorted(folders), images=images)


def _walk(root: Path, relative: str) -> Iterator[tuple[Path, list[str]]]:
    """Every directory under `relative` with its file names, hidden ones left out."""
    for directory, subfolders, files in os.walk(resolve(root, relative)):
        subfolders[:] = sorted(s for s in subfolders if not s.startswith("."))
        yield Path(directory), sorted(f for f in files if not f.startswith("."))


def images_under(root: Path, relative: str) -> list[str]:
    """Image paths relative to the root, subfolders included."""
    base = root.resolve()
    return [
        (directory / name).relative_to(base).as_posix()
        for directory, files in _walk(root, relative)
        for name in files
        if is_image(name)
    ]


class LabelScan(BaseModel):
    # image path relative to the root -> {source: labels}
    images: dict[str, dict[str, set[str]]]
    unreadable: int


def scan_labels(root: Path, relative: str) -> LabelScan:
    base = root.resolve()
    images: dict[str, dict[str, set[str]]] = {}
    unreadable = 0
    for directory, files in _walk(root, relative):
        names = [f for f in files if is_image(f)]
        matched = sidecars.match(names, files)
        for name in names:
            by_source: dict[str, set[str]] = {}
            for label_file, source in matched.get(name, []):
                try:
                    path = resolve(base, (directory / label_file).relative_to(base).as_posix())
                    labels = sidecars.read_labels(path)
                except (OSError, ValueError):
                    unreadable += 1
                    continue
                by_source.setdefault(source, set()).update(labels)
            images[(directory / name).relative_to(base).as_posix()] = by_source
    return LabelScan(images=images, unreadable=unreadable)


def _labels_from(by_source: dict[str, set[str]], sources: list[str]) -> set[str]:
    return set().union(*(v for k, v in by_source.items() if not sources or k in sources))


def select(scan: LabelScan, labels: list[str], sources: list[str]) -> list[str]:
    wanted = set(labels)
    return [p for p, by in scan.images.items() if wanted & _labels_from(by, sources)]


class LabelSummary(BaseModel):
    images: int
    with_labels: int
    unreadable: int
    sources: list[str]
    labels: list[tuple[str, int]]


def summarise(scan: LabelScan, sources: list[str], limit: int = 500) -> LabelSummary:
    counts: Counter[str] = Counter()
    with_labels = 0
    for by_source in scan.images.values():
        found = _labels_from(by_source, sources)
        with_labels += bool(found)
        counts.update(found)
    return LabelSummary(
        images=len(scan.images),
        with_labels=with_labels,
        unreadable=scan.unreadable,
        sources=sorted({s for by in scan.images.values() for s in by}),
        labels=sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit],
    )


def image_size(path: Path) -> tuple[int, int]:
    """Width and height as a browser shows them (EXIF rotation applied)."""
    with Image.open(path) as image:
        width, height = image.size
        rotated = image.getexif().get(EXIF_ORIENTATION, 1) >= 5
    return (height, width) if rotated else (width, height)

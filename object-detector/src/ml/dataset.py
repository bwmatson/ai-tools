"""Snapshots: a project's labelled photos as a read-only COCO dataset.

A snapshot folder is named by the hash of what is in it. A photo's split is
fixed the first time it is seen, and photos that look the same share one.
"""

import hashlib
import json
import shutil
from enum import StrEnum
from pathlib import Path

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict

from src import coco, folders
from src.models import ImageRecord

ANNOTATIONS = "_annotations.coco.json"


class Split(StrEnum):
    TRAIN = "train"
    VALID = "valid"
    TEST = "test"


class Snapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: Path
    hash: str
    classes: list[str]
    counts: dict[Split, int]


def look(path: Path) -> str:
    """A difference hash: equal for resized or re-saved copies of one photo."""
    with Image.open(path) as image:
        small = ImageOps.exif_transpose(image).convert("L").resize((9, 8))
    pixels = list(small.tobytes())
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = bits << 1 | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
    return f"{bits:016x}"


def assign(looks: list[str], known: dict[str, Split]) -> dict[str, Split]:
    """Keep what is known; spread the new: roughly 8 train, 1 valid, 1 test."""
    splits = dict(known)
    for key in sorted(set(looks) - set(splits), key=lambda k: hashlib.sha256(k.encode()).digest()):
        missing = [s for s in Split if s not in splits.values()]
        if missing:  # every split gets one first, training before the rest
            splits[key] = missing[0]
        else:
            bucket = hashlib.sha256(key.encode()).digest()[0] % 10
            splits[key] = {0: Split.VALID, 1: Split.TEST}.get(bucket, Split.TRAIN)
    return splits


def copy_upright(source: Path, target: Path) -> None:
    """As the labeller saw it: boxes are in the EXIF-rotated picture's pixels."""
    with Image.open(source) as image:
        plain = image.format in ("JPEG", "PNG") and image.getexif().get(0x0112, 1) == 1
        if plain and image.mode == "RGB":
            shutil.copyfile(source, target)
        else:
            ImageOps.exif_transpose(image).convert("RGB").save(target, "JPEG", quality=95)


def _file_name(record: ImageRecord) -> str:
    suffix = Path(record.path).suffix.lower()
    return f"{record.id}{suffix if suffix == '.png' else '.jpg'}"


def _labelled(images: list) -> list[ImageRecord]:
    """The photos to train on, by path; refused if they are too few."""
    labelled = sorted((i for i in images if i.usable), key=lambda i: i.path)
    if len(labelled) < 3 or not any(i.boxes for i in labelled):
        raise ValueError("label at least 3 images, some with boxes, before training")
    return labelled


def _splits(splits_file: Path, looks: list[str]) -> dict[str, Split]:
    """Each look's split, keeping those decided before and remembering the rest."""
    known = json.loads(splits_file.read_text()) if splits_file.exists() else {}
    splits = assign(looks, {k: Split(v) for k, v in known.items()})
    splits_file.parent.mkdir(parents=True, exist_ok=True)
    splits_file.write_text(json.dumps(splits, sort_keys=True, indent=1))
    return splits


def _name(
    classes: list[str],
    labelled: list[ImageRecord],
    sources: dict[int, Path],
    split_of: dict[int, Split],
) -> str:
    """The hash of what is in the snapshot."""
    digest = hashlib.sha256(json.dumps(classes).encode())
    for image in labelled:
        content = hashlib.sha256(sources[image.id].read_bytes()).hexdigest()
        boxes = [b.model_dump(exclude={"suggested", "from_label"}) for b in image.boxes]
        entry = [split_of[image.id], image.id, content, image.width, image.height, boxes]
        digest.update(json.dumps(entry, sort_keys=True).encode())
    return digest.hexdigest()[:16]


def _build(
    target: Path,
    classes: list[str],
    parts: dict[Split, list[ImageRecord]],
    sources: dict[int, Path],
) -> None:
    """Write the snapshot's folder: all of it, read-only, or none."""
    building = target.with_name(f".{target.name}")
    shutil.rmtree(building, ignore_errors=True)
    for split, members in parts.items():
        if not members:
            continue
        (building / split).mkdir(parents=True)
        for image in members:
            copy_upright(sources[image.id], building / split / _file_name(image))
        annotations = coco.document(classes, [(i, _file_name(i)) for i in members])
        (building / split / ANNOTATIONS).write_text(json.dumps(annotations))
    for file in building.rglob("*"):
        if file.is_file():
            file.chmod(0o444)
    building.rename(target)


def snapshot(
    root: folders.Root, data_dir: Path, project_id: int, classes: list[str], images: list
) -> Snapshot:
    labelled = _labelled(images)
    sources = {i.id: folders.image_path(root, i.path) for i in labelled}
    looks = {i.id: look(sources[i.id]) for i in labelled}
    if len(set(looks.values())) < 2:
        raise ValueError("the labelled images all look the same; label different ones")

    splits_file = data_dir / "projects" / str(project_id) / "splits.json"
    splits = _splits(splits_file, list(looks.values()))
    split_of = {i.id: splits[looks[i.id]] for i in labelled}
    name = _name(classes, labelled, sources, split_of)

    parts = {s: [i for i in labelled if split_of[i.id] == s] for s in Split}
    target = data_dir / "snapshots" / name
    if not target.exists():
        _build(target, classes, parts, sources)
    return Snapshot(
        path=target, hash=name, classes=classes, counts={s: len(m) for s, m in parts.items()}
    )

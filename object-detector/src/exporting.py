"""A project's labelled photos as a zipped dataset, COCO or YOLO, for other tools.

Photos are copies, upright as the labeller showed them; the originals are only
read. The split is made from the photos' looks, so near-copies stay together.
"""

import json
import tempfile
import zipfile
from pathlib import Path

from src import coco, folders
from src.ml.dataset import ANNOTATIONS, Split, assign, copy_upright, look
from src.models import DatasetFormat, ImageRecord, Place

# YOLO calls the middle split "val".
YOLO_SPLITS = {Split.TRAIN: "train", Split.VALID: "val", Split.TEST: "test"}


def file_name(record: ImageRecord) -> str:
    """Recognisably the original, and unique: two folders may both hold a.jpg."""
    source = Path(record.path)
    suffix = ".png" if source.suffix.lower() == ".png" else ".jpg"
    return f"{record.id}-{source.stem}{suffix}"


def yolo_line(classes: list[str], box: Place, width: int, height: int) -> str:
    """Class number, centre and size as fractions of the image."""
    values = (
        (box.x + box.width / 2) / width,
        (box.y + box.height / 2) / height,
        box.width / width,
        box.height / height,
    )
    numbers = " ".join(f"{v:.6f}" for v in values)
    return f"{classes.index(box.class_name)} {numbers}\n"


def yolo_labels(classes: list[str], image: ImageRecord) -> str:
    """One line a box."""
    return "".join(yolo_line(classes, box, image.width, image.height) for box in image.boxes)


def data_yaml(classes: list[str], splits: set[Split]) -> str:
    # A YOLO trainer needs a `val`: with too few photos for one, it gets train's.
    valid = Split.VALID if Split.VALID in splits else Split.TRAIN
    lines = [f"train: images/{YOLO_SPLITS[Split.TRAIN]}", f"val: images/{YOLO_SPLITS[valid]}"]
    if Split.TEST in splits:
        lines.append(f"test: images/{YOLO_SPLITS[Split.TEST]}")
    # A JSON string is a YAML string, whatever is in the class name.
    lines.append("names:")
    lines += [f"  {number}: {json.dumps(name)}" for number, name in enumerate(classes)]
    return "\n".join(lines) + "\n"


def _add_photo(
    archive: zipfile.ZipFile,
    scratch: str,
    format: DatasetFormat,
    split: Split,
    image: ImageRecord,
    source: Path,
    classes: list[str],
) -> None:
    """One photo, upright, and in YOLO's layout its labels."""
    name = file_name(image)
    copy = (Path(scratch) / "photo").with_suffix(Path(name).suffix)
    copy_upright(source, copy)
    if format == DatasetFormat.COCO:
        archive.write(copy, f"{split}/{name}")
    else:
        folder = YOLO_SPLITS[split]
        archive.write(copy, f"images/{folder}/{name}")
        label = f"labels/{folder}/{Path(name).stem}.txt"
        archive.writestr(label, yolo_labels(classes, image))
    copy.unlink()


def _add_splits(
    archive: zipfile.ZipFile,
    format: DatasetFormat,
    parts: dict[Split, list[ImageRecord]],
    sources: dict[int, Path],
    classes: list[str],
) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        for split, members in parts.items():
            for image in members:
                _add_photo(archive, scratch, format, split, image, sources[image.id], classes)
            if format == DatasetFormat.COCO:
                document = coco.document(classes, [(i, file_name(i)) for i in members])
                archive.writestr(f"{split}/{ANNOTATIONS}", json.dumps(document))


def write(
    root: folders.Root,
    target: Path,
    format: DatasetFormat,
    classes: list[str],
    images: list[ImageRecord],
) -> None:
    """Zip the dataset into `target`. `images` are the labelled ones; those whose
    boxes couldn't be read are left out, and listed in it."""
    unread = [i for i in images if not i.usable]
    images = [i for i in images if i.usable]
    sources = {i.id: folders.image_path(root, i.path) for i in images}
    looks = {i.id: look(sources[i.id]) for i in images}
    splits = assign(list(looks.values()), {})
    parts = {s: [i for i in images if splits[looks[i.id]] == s] for s in Split}
    parts = {split: members for split, members in parts.items() if members}
    # Photos are compressed already: stored as they are.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        _add_splits(archive, format, parts, sources, classes)
        if unread:
            listed = "".join(f"{i.path}: {i.read_error}\n" for i in unread)
            archive.writestr("LEFT_OUT.txt", f"Labelled, but not in this export:\n{listed}")
        if format == DatasetFormat.YOLO:
            archive.writestr("data.yaml", data_yaml(classes, set(parts)))

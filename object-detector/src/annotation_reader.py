"""Reading boxes back from a project's files. What can't be read is an error with
its reason, never a photo without objects."""

import json
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ValidationError

from src import folders
from src.annotation_files import CONFIRMED_JSON, LABELS, name_in, yolo_name
from src.models import DatasetFormat, ImageRecord, Place, Saving

# Documents kept in memory, as opening each photo would read all of one again.
DOCUMENTS = 4


class Found(BaseModel):
    boxes: list[Place] = []
    error: str | None = None
    # Classes in the file that the project doesn't have.
    unknown: list[str] = []


class Unreadable(ValueError):
    pass


def _place(name: object, x: float, y: float, width: float, height: float, image) -> Place:
    """The box, cut to the photo: other tools let one reach over its edge."""
    slack = 1e-6 * max(image.width, image.height)
    if x < 0 or y < 0 or x + width > image.width + slack or y + height > image.height + slack:
        right, bottom = min(x + width, image.width), min(y + height, image.height)
        x, y = max(x, 0), max(y, 0)
        width, height = right - x, bottom - y
    return Place(class_name=name, x=x, y=y, width=width, height=height)


def _whole(value: float, size: int) -> float:
    """YOLO keeps six decimals of the photo's size: undo what that did to whole
    pixels, which is what people draw."""
    near = round(value)
    return float(near) if abs(value - near) <= 2e-6 * size else value


def _coco_index(text: str) -> dict[str, dict]:
    """Each photo's entry by file name, with its boxes as (class, bbox)."""
    document = json.loads(text)
    names = {row["id"]: row["name"] for row in document["categories"]}
    by_id = {row["id"]: {**row, "boxes": []} for row in document["images"]}
    for row in document["annotations"]:
        if row["image_id"] in by_id:
            by_id[row["image_id"]]["boxes"].append((names.get(row["category_id"]), row["bbox"]))
    found: dict[str, dict] = {}
    for entry in by_id.values():
        # Two entries for a photo: no telling which is right.
        entry["twice"] = entry["file_name"] in found
        found[entry["file_name"]] = entry
    return found


class Reader:
    def __init__(self, root: folders.Root) -> None:
        self._root = root
        self._documents: dict[Path, tuple[tuple, dict[str, dict]]] = {}

    def read(
        self,
        saving: Saving,
        format: DatasetFormat,
        classes: list[str],
        images: list[ImageRecord],
    ) -> dict[int, Found]:
        """These photos' confirmed boxes in one format, by the photos' ids."""
        one = self._from_coco if format == DatasetFormat.COCO else self._from_yolo
        return {image.id: self._found(one, saving, classes, image) for image in images}

    def _found(
        self,
        one: Callable[[Saving, ImageRecord], list[Place]],
        saving: Saving,
        classes: list[str],
        image: ImageRecord,
    ) -> Found:
        """One photo's boxes, or why they can't be had."""
        try:
            boxes = one(saving, image)
        except ValidationError:
            return Found(error="its file has a box that can't be read")
        except Unreadable as error:
            return Found(error=str(error))
        except FileNotFoundError as error:
            return Found(error=f"{Path(error.filename or '').name} is missing")
        except (OSError, folders.OutsideRoot, ValueError, KeyError, TypeError) as error:
            return Found(error=f"its file can't be read ({type(error).__name__}: {error})")
        unknown = sorted({b.class_name for b in boxes} - set(classes))
        if unknown:
            error = f"its file has a class this project doesn't: {', '.join(unknown)}"
            return Found(error=error, unknown=unknown)
        return Found(boxes=boxes)

    def _document(self, path: Path) -> dict[str, dict]:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        kept = self._documents.pop(path, None)
        if not kept or kept[0] != stamp:
            kept = (stamp, _coco_index(path.read_text(encoding="utf-8")))
        self._documents[path] = kept
        while len(self._documents) > DOCUMENTS:
            del self._documents[next(iter(self._documents))]
        return kept[1]

    def _from_coco(self, saving: Saving, image: ImageRecord) -> list[Place]:
        path = folders.resolve(self._root, f"{saving.place.base}/{CONFIRMED_JSON}")
        entry = self._document(path).get(name_in(saving.place, image.path))
        if entry is None:
            raise Unreadable(f"it isn't in {CONFIRMED_JSON}")
        if entry["twice"]:
            raise Unreadable(f"it is in {CONFIRMED_JSON} more than once")
        size = (entry.get("width"), entry.get("height"))
        if None not in size and size != (image.width, image.height):
            raise Unreadable(f"{CONFIRMED_JSON} has it as {size[0]}×{size[1]} pixels")
        if any(name is None for name, _ in entry["boxes"]):
            raise Unreadable(f"{CONFIRMED_JSON} has a box of no known class on it")
        return [_place(name, *bbox, image) for name, bbox in entry["boxes"]]

    def _from_yolo(self, saving: Saving, image: ImageRecord) -> list[Place]:
        name = f"{LABELS}/{yolo_name(name_in(saving.place, image.path))}"
        path = folders.resolve(self._root, f"{saving.place.base}/{name}")
        boxes = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            number, *values = line.split()
            if len(values) != 4 or not 0 <= int(number) < len(saving.names):
                raise Unreadable(f"{name} has a line that isn't one of this project's boxes")
            x, y, width, height = (float(v) for v in values)
            width, height = width * image.width, height * image.height
            left, top = x * image.width - width / 2, y * image.height - height / 2
            boxes.append(
                _place(
                    saving.names[int(number)],
                    _whole(left, image.width),
                    _whole(top, image.height),
                    _whole(width, image.width),
                    _whole(height, image.height),
                    image,
                )
            )
        return boxes


def same_boxes(some: list, others: list, image: ImageRecord) -> bool:
    """The same boxes in any order, give or take what YOLO's rounding does."""
    slack = max(4e-6 * max(image.width, image.height), 1e-6)
    left = list(others)
    for box in some:
        match = next(
            (
                o
                for o in left
                if o.class_name == box.class_name
                and all(
                    abs(getattr(o, side) - getattr(box, side)) <= slack
                    for side in ("x", "y", "width", "height")
                )
            ),
            None,
        )
        if match is None:
            return False
        left.remove(match)
    return not left

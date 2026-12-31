"""A project's boxes in files with its photos, for other tools: COCO, one file for
all the photos, and YOLO, one a photo.

    <base>/annotations/confirmed.json   <base>/annotations/draft.json
    <base>/labels/<photo>.txt           <base>/labels_draft/<photo>.txt
    <base>/data.yaml                    YOLO's class names

The worker writes them, as the app may only read the drives. Files the app didn't
make are never replaced: `in_the_way` is asked before a format is first used.
"""

import json
import os
from pathlib import Path

from src import folders
from src.exporting import yolo_line
from src.models import DatasetFormat, DatasetPlace, FileItem, FileState, FileWork

ANNOTATIONS, LABELS, LABELS_DRAFT, NAMES = "annotations", "labels", "labels_draft", "data.yaml"
CONFIRMED_JSON, DRAFT_JSON = f"{ANNOTATIONS}/confirmed.json", f"{ANNOTATIONS}/draft.json"
MADE = {
    DatasetFormat.COCO: (CONFIRMED_JSON, DRAFT_JSON),
    DatasetFormat.YOLO: (LABELS, LABELS_DRAFT, NAMES),
}
NAMES_NOTE = """\
# Class names for labels/, written by object-detector. To train, use the app's YOLO
# export: beside photos kept in the folder itself a trainer looks for <photo>.txt,
# which are image-level labels here, and it takes a photo without a file as empty.
"""


class FileProblem(ValueError):
    """A file that can't be read or may not be written, said for a person."""


def place_of(folder: str, paths: list[str]) -> DatasetPlace:
    """Where a project's files go: beside its `images` folder when the photos are in
    one, else in the project's folder."""
    folder = Path(folder.strip("/")).as_posix()
    base = folders.dataset_of(folder)
    if base != folder:
        return DatasetPlace(base=base, photos=folder)
    inside = {Path(p).relative_to(folder).parts[0] for p in paths if _under(p, folder)}
    if len(inside) == 1 and (name := inside.pop()).lower() == "images":
        if not any(Path(p).parent.as_posix() == folder for p in paths):
            return DatasetPlace(base=folder, photos=f"{folder}/{name}")
    return DatasetPlace(base=folder, photos=folder)


def _under(path: str, folder: str) -> bool:
    return Path(path).is_relative_to(folder)


def in_the_way(root: folders.Root, place: DatasetPlace, format: DatasetFormat) -> list[str]:
    """What is already there that this format would have to replace."""
    base = folders.resolve(root, place.base)
    return [name for name in MADE[format] if (base / name).exists() or (base / name).is_symlink()]


def name_in(place: DatasetPlace, path: str) -> str:
    """What the files call a photo."""
    return os.path.relpath(path, place.photos)


def yolo_name(file_name: str) -> str:
    return Path(file_name).with_suffix(".txt").as_posix()


def _replace(path: Path, text: str) -> None:
    """All of the new file or all of the old one, never part of either."""
    partial = path.with_name(f".{path.name}.partial")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def _writable(base: Path, name: str) -> Path:
    """A path under `base`, its folders made. A link could lead out of it."""
    path = base / name
    if any(p.is_symlink() for p in (path, *path.parents) if p != base and p.is_relative_to(base)):
        raise FileProblem(f"{name} is, or is in, a link, so it was not written")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _load(path: Path) -> dict:
    """A COCO document, or an empty one when there is none."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {
            "info": {"description": "Written by object-detector"},
            "images": [],
            "annotations": [],
            "categories": [],
        }
    except ValueError as error:
        raise FileProblem(f"{path.name} is not readable JSON, so it was left as it is") from error
    if not isinstance(found, dict) or not all(
        isinstance(found.get(key), list) for key in ("images", "annotations", "categories")
    ):
        raise FileProblem(f"{path.name} is not a COCO file, so it was left as it is")
    return found


def _next(rows: list[dict]) -> int:
    return max((row["id"] for row in rows), default=0) + 1


def _has(document: dict, numbers: dict[str, int], item: FileItem) -> bool:
    """Is the photo there with just these boxes? Then its entry stays, with whatever
    another tool added to it."""
    entries = [r for r in document["images"] if r["file_name"] == item.file_name]
    if len(entries) != 1:
        return False
    there = [
        (r["category_id"], r["bbox"])
        for r in document["annotations"]
        if r["image_id"] == entries[0]["id"]
    ]
    return there == [
        (numbers[b.class_name], [b.x, b.y, b.width, b.height]) for b in item.boxes
    ] and (entries[0].get("width"), entries[0].get("height")) == (item.width, item.height)


def _relabel(document: dict, items: list[FileItem]) -> None:
    """Bring the labels on entries already there up to date, leaving the rest."""
    given = {item.file_name: item.labels for item in items if item.labels}
    for entry in document["images"]:
        if entry["file_name"] in given:
            entry["labels"] = given[entry["file_name"]]


def _numbers(document: dict, names: list[str]) -> dict[str, int]:
    """Each class's category id, adding those the file lacks."""
    numbers = {row["name"]: row["id"] for row in document["categories"]}
    for name in names:
        if name not in numbers:
            numbers[name] = _next(document["categories"])
            document["categories"].append({"id": numbers[name], "name": name})
    return numbers


def _add_entries(
    document: dict, numbers: dict[str, int], ids: dict[str, int], put: list[FileItem]
) -> None:
    """Add these photos and their boxes; a photo in `ids` keeps the id it had."""
    fresh = max(_next(document["images"]), max(ids.values(), default=0) + 1)
    annotation = _next(document["annotations"])
    for item in put:
        image_id = ids.get(item.file_name)
        if image_id is None:
            image_id, fresh = fresh, fresh + 1
        entry = {
            "id": image_id,
            "file_name": item.file_name,
            "width": item.width,
            "height": item.height,
        }
        if item.labels:
            entry["labels"] = item.labels
        document["images"].append(entry)
        for box in item.boxes:
            document["annotations"].append(
                {
                    "id": annotation,
                    "image_id": image_id,
                    "category_id": numbers[box.class_name],
                    "bbox": [box.x, box.y, box.width, box.height],
                    "area": box.width * box.height,
                    "iscrowd": 0,
                }
            )
            annotation += 1


def _update_coco(
    path: Path, names: list[str], put: list[FileItem], drop: list[FileItem], keep_empty: bool
) -> None:
    """Replace these photos' entries. The others stay as they are, whatever another
    tool has added to them."""
    document = _load(path)
    before = json.dumps(document)
    numbers = _numbers(document, names)
    ids = {row["file_name"]: row["id"] for row in document["images"]}
    _relabel(document, put)
    put = [item for item in put if not _has(document, numbers, item)]
    touched = {item.file_name for item in [*put, *drop]}
    gone = {ids[name] for name in touched if name in ids}
    document["images"] = [r for r in document["images"] if r["file_name"] not in touched]
    document["annotations"] = [r for r in document["annotations"] if r["image_id"] not in gone]
    _add_entries(document, numbers, ids, put)
    if not document["images"] and not keep_empty:
        path.unlink(missing_ok=True)
    elif json.dumps(document) != before:
        _replace(path, json.dumps(document))


def _write_coco(base: Path, work: FileWork) -> None:
    confirmed = [i for i in work.items if i.state == FileState.CONFIRMED]
    drafts = [i for i in work.items if i.state == FileState.DRAFT]
    others = [i for i in work.items if i.state != FileState.DRAFT]
    # The confirmed ones first: until they are written, the draft is the only copy.
    if confirmed:
        path = _writable(base, CONFIRMED_JSON)
        _update_coco(path, work.names, confirmed, [], keep_empty=True)
    if drafts or (base / DRAFT_JSON).exists():
        _update_coco(_writable(base, DRAFT_JSON), work.names, drafts, others, keep_empty=False)


def _remove(base: Path, folder: str, name: str) -> None:
    path = base / folder / name
    if path.is_symlink() or not path.is_file():
        return
    path.unlink()
    for parent in path.parents:
        # The folders made for it, once nothing is in them.
        if not parent.is_relative_to(base / folder) or any(parent.iterdir()):
            return
        parent.rmdir()


def _write_names(base: Path, classes: list[str]) -> None:
    listed = "".join(f"  {n}: {json.dumps(name)}\n" for n, name in enumerate(classes))
    names = _writable(base, NAMES)
    text = f"{NAMES_NOTE}names:\n{listed}"
    if not names.is_file() or names.read_text(encoding="utf-8") != text:
        _replace(names, text)


def _write_labels(base: Path, classes: list[str], item: FileItem) -> str | None:
    """One photo's own file. What stopped it, if something did."""
    if item.shares_name_with:
        return f"YOLO would give it the same file as {item.shares_name_with}: rename one"
    name = yolo_name(item.file_name)
    if item.state != FileState.NONE:
        folder = LABELS if item.state == FileState.CONFIRMED else LABELS_DRAFT
        lines = [yolo_line(classes, box, item.width, item.height) for box in item.boxes]
        try:
            _replace(_writable(base, f"{folder}/{name}"), "".join(lines))
        except FileProblem as problem:
            return str(problem)
    if item.state != FileState.DRAFT:
        _remove(base, LABELS_DRAFT, name)
    return None


def _write_yolo(base: Path, work: FileWork) -> dict[int, str]:
    """What stopped a photo's own file, by its id."""
    _write_names(base, work.names)
    problems = {}
    for item in work.items:
        if problem := _write_labels(base, work.names, item):
            problems[item.image_id] = problem
    return problems


def write(root: folders.Root, work: FileWork) -> dict[int, str]:
    """Bring one project's files up to date. Returns what stopped single photos, by
    id; raises FileProblem or OSError when none could be written."""
    base = folders.resolve(root, work.place.base)
    problems = {item.image_id: item.problem for item in work.items if item.problem}
    work = work.model_copy(update={"items": [i for i in work.items if not i.problem]})
    if not work.items:
        return problems
    if DatasetFormat.COCO in work.formats:
        try:
            _write_coco(base, work)
        except (KeyError, TypeError) as error:
            raise FileProblem(
                f"a COCO file in {ANNOTATIONS} has an entry that can't be read: {error!r}"
            ) from error
    if DatasetFormat.YOLO in work.formats:
        problems |= _write_yolo(base, work)
    return problems

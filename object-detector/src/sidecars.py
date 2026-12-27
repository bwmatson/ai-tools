"""Label files beside an image: `<base>.txt|json`, or `<base>.<source>.txt|json`."""

import json
from collections.abc import Iterable
from pathlib import Path

LABEL_EXTENSIONS = {".txt", ".json"}


def match(
    image_names: Iterable[str], file_names: Iterable[str]
) -> dict[str, list[tuple[str, str]]]:
    """For one directory: image name -> [(label file name, source)]; source "" if none."""
    by_stem: dict[str, list[str]] = {}
    for name in image_names:
        by_stem.setdefault(Path(name).stem, []).append(name)
    found: dict[str, list[tuple[str, str]]] = {}
    for name in file_names:
        path = Path(name)
        if path.suffix.lower() not in LABEL_EXTENSIONS:
            continue
        stem, source = path.stem, ""
        if stem not in by_stem:
            stem, _, source = stem.rpartition(".")
        for image in by_stem.get(stem, []):
            found.setdefault(image, []).append((name, source))
    return found


def _strip_category(label: str) -> str:
    _, separator, rest = label.strip().partition(":")
    return rest.strip() if separator and rest.strip() else label.strip()


def read_labels(path: Path) -> set[str]:
    """The labels in one file. Raises ValueError for a file it can't read.

    Text: comma or newline separated, each with an optional `category:` prefix.
    JSON: a list of strings, or an object with such a list under `labels` or `tags`.
    """
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("labels", data.get("tags"))
        if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
            raise ValueError(f"unsupported JSON layout: {path.name}")
        items = data
    else:
        items = text.replace("\n", ",").split(",")
    return {label for label in (_strip_category(item) for item in items) if label}

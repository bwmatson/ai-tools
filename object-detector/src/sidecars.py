"""Label files beside an image: `<base>.txt|json`, or `<base>.<source>.txt|json`."""

import json
from collections.abc import Iterable
from pathlib import Path

from src import labels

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


def _tidy(label: str) -> str:
    return labels.joined(*labels.split(label))


def read_labels(path: Path) -> set[str]:
    """The labels in one file. Raises ValueError for a file it can't read.

    Text: comma or newline separated, each with an optional `category:` prefix, which is kept.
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
    return {label for label in (_tidy(item) for item in items) if label}

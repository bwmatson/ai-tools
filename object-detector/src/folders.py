"""Reading the images root: folders, photos and their label files."""

import os
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict

from src import labels as naming
from src import sidecars
from src.models import CategoryUse

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
EXIF_ORIENTATION = 0x0112
READERS = 16


class OutsideRoot(ValueError):
    pass


def _is(path: Path, identity: os.stat_result) -> bool:
    try:
        return os.path.samestat(path.stat(), identity)
    except FileNotFoundError:
        return False


class Root(BaseModel):
    """The tree photos are browsed in, less the folders that must never be opened."""

    model_config = ConfigDict(frozen=True)

    path: Path
    excluded: tuple[str, ...] = ()  # relative to `path`

    def blocks(self, target: Path) -> bool:
        """Is `target` an excluded folder or inside one?

        Windows drives ignore case and give folders short names too, so the
        names are compared case-folded and the files themselves by identity.
        """
        base = self.path.resolve()
        for name in self.excluded:
            barred = base / name
            parts = [p.casefold() for p in barred.parts]
            if [p.casefold() for p in target.parts[: len(parts)]] == parts:
                return True
            try:
                identity = barred.stat()
            except FileNotFoundError:
                continue
            if any(_is(p, identity) for p in (target, *target.parents) if p != base):
                return True
        return False


def resolve(root: Root, relative: str) -> Path:
    """`relative` under the root; refuses anything outside it or excluded."""
    base = root.path.resolve()
    target = (base / relative).resolve()
    if not target.is_relative_to(base) or root.blocks(target):
        raise OutsideRoot(relative)
    return target


def is_image(name: str) -> bool:
    return Path(name).suffix.lower() in IMAGE_EXTENSIONS


class Listing(BaseModel):
    path: str
    folders: list[str]
    images: int


def listing(root: Root, relative: str) -> Listing:
    directory = resolve(root, relative)
    with os.scandir(directory) as entries:
        folders, images = [], 0
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                if not root.blocks(directory / entry.name):
                    folders.append(entry.name)
            elif is_image(entry.name):
                images += 1
    return Listing(path=relative, folders=sorted(folders), images=images)


def _entries(directory: Path) -> tuple[list[str], set[str], list[Path]]:
    """A directory's file names, which of them are links, and its folders; hidden
    ones are left out."""
    files, links, subfolders = [], set(), []
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                subfolders.append(directory / entry.name)
                continue
            files.append(entry.name)
            if entry.is_symlink():
                links.add(entry.name)
    return files, links, subfolders


def _walk(root: Root, relative: str) -> Iterator[tuple[Path, list[str], set[str]]]:
    """Every directory under `relative`: its file names and which of them are links.

    Hidden and excluded ones are left out; linked folders are not entered.
    """
    pending = [resolve(root, relative)]
    while pending:
        directory = pending.pop()
        try:
            files, links, subfolders = _entries(directory)
        except OSError:
            continue
        pending.extend(sorted((s for s in subfolders if not root.blocks(s)), reverse=True))
        yield directory, sorted(files), links


def images_under(root: Root, relative: str) -> list[str]:
    """Image paths relative to the root, subfolders included."""
    base = root.path.resolve()
    return [
        (directory / name).relative_to(base).as_posix()
        for directory, files, _ in _walk(root, relative)
        for name in files
        if is_image(name)
    ]


class LabelScan(BaseModel):
    # image path relative to the root -> {source: labels}
    images: dict[str, dict[str, set[str]]]
    unreadable: int


def _read(root: Root, path: Path, is_link: bool) -> set[str] | None:
    """A label file's labels, or None if it can't be read."""
    try:
        if is_link:  # only a link can lead somewhere the walk would not go
            path = resolve(root, path.relative_to(root.path.resolve()).as_posix())
        return sidecars.read_labels(path)
    except (OSError, ValueError):
        return None


# The source of the labels folders are named for.
FROM_FOLDER = "folder"


def _named_for(below: Path) -> set[str]:
    """The labels of the folders a photo is in, those below the chosen one."""
    return {label for part in below.parts if (label := naming.of_folder(part))}


# image, source, label file, is a link
_LabelFile = tuple[str, str, Path, bool]


def _gather(root: Root, relative: str) -> tuple[dict[str, dict[str, set[str]]], list[_LabelFile]]:
    """Every photo with what its folders say, and the label files left to read."""
    base = root.path.resolve()
    chosen = resolve(root, relative)
    images: dict[str, dict[str, set[str]]] = {}
    wanted: list[_LabelFile] = []
    for directory, files, links in _walk(root, relative):
        names = [f for f in files if is_image(f)]
        matched = sidecars.match(names, files)
        named = _named_for(directory.relative_to(chosen))
        for name in names:
            image = (directory / name).relative_to(base).as_posix()
            images[image] = {FROM_FOLDER: set(named)} if named else {}
            for label_file, source in matched.get(name, []):
                wanted.append((image, source, directory / label_file, label_file in links))
    return images, wanted


def scan_labels(root: Root, relative: str) -> LabelScan:
    images, wanted = _gather(root, relative)
    unreadable = 0
    # Each read waits on the drive, so many at once are far faster than one by one.
    with ThreadPoolExecutor(READERS) as pool:
        results = pool.map(lambda w: _read(root, w[2], w[3]), wanted)
        for (image, source, _, _), labels in zip(wanted, results, strict=True):
            if labels is None:
                unreadable += 1
            else:
                images[image].setdefault(source, set()).update(labels)
    return LabelScan(images=images, unreadable=unreadable)


# The source of the classes boxed in the app, beside those of the label files.
DRAWN_HERE = "drawn here"


def with_boxes(scan: LabelScan, boxed: list[tuple[str, str]]) -> LabelScan:
    """The scan with the classes boxed on its photos as one more source. The scan
    given is kept, so it stays as it was."""
    images = dict(scan.images)
    for path, name in boxed:
        by_source = images.get(path, {})
        drawn = by_source.get(DRAWN_HERE, set()) | {name}
        images[path] = {**by_source, DRAWN_HERE: drawn}
    return LabelScan(images=images, unreadable=scan.unreadable)


def dataset_of(folder: str) -> str:
    """The folder a dataset is kept in: photos may be in it, or in its `images`."""
    path = Path(folder.strip("/"))
    if path.name.lower() == "images" and path.parent != Path("."):
        return path.parent.as_posix()
    return path.as_posix()


def same_dataset(root: Root, one: str, other: str) -> bool:
    """Do two project folders hold the same dataset, however they are spelled?"""
    one, other = dataset_of(one), dataset_of(other)
    if one == other:
        return True
    try:
        return os.path.samefile(root.path / one, root.path / other)
    except OSError:
        return False


def by_label(scan: LabelScan) -> dict[str, dict[str, list[str]]]:
    """For every photo, {label: the sources that give it}."""
    found: dict[str, dict[str, list[str]]] = {}
    for image, by_source in scan.images.items():
        labels: dict[str, list[str]] = {}
        for source in sorted(by_source):
            for label in sorted(by_source[source]):
                labels.setdefault(label, []).append(source)
        found[image] = labels
    return found


def by_source(labels: dict[str, list[str]]) -> dict[str, set[str]]:
    """The reverse of `by_label`, for one photo."""
    found: dict[str, set[str]] = {}
    for label, sources in labels.items():
        for source in sources:
            found.setdefault(source, set()).add(label)
    return found


def _labels_from(by_source: dict[str, set[str]], sources: list[str]) -> set[str]:
    return set().union(*(v for k, v in by_source.items() if not sources or k in sources))


def select(scan: LabelScan, wanted: list[str], sources: list[str]) -> list[str]:
    """Photos with any of these labels. One with no category means that name in any,
    but not in those that are context: it was chosen before categories were kept."""
    exact = set(wanted)
    bare = {label for label in exact if not naming.split(label)[0]}

    def has(label: str) -> bool:
        category, name = naming.split(label)
        return label in exact or (name in bare and naming.use_of(category, {}) == CategoryUse.BOX)

    return [p for p, by in scan.images.items() if any(map(has, _labels_from(by, sources)))]


class LabelSummary(BaseModel):
    images: int
    with_labels: int
    unreadable: int
    sources: list[str]
    labels: list[tuple[str, int]]
    # What the project does with each category among them.
    uses: dict[str, CategoryUse] = {}


def summarise(
    scan: LabelScan,
    sources: list[str],
    chosen: dict[str, CategoryUse] | None = None,
    limit: int = 500,
) -> LabelSummary:
    """The labels and how many photos have each, at most `limit` of one category."""
    counts: Counter[str] = Counter()
    with_labels = 0
    for by_source in scan.images.values():
        found = _labels_from(by_source, sources)
        with_labels += bool(found)
        counts.update(found)
    taken: Counter[str] = Counter()
    listed = []
    for label, number in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        category = naming.split(label)[0]
        taken[category] += 1
        if taken[category] <= limit:
            listed.append((label, number))
    return LabelSummary(
        images=len(scan.images),
        with_labels=with_labels,
        unreadable=scan.unreadable,
        sources=sorted({s for by in scan.images.values() for s in by}),
        labels=listed,
        uses={c: naming.use_of(c, chosen or {}) for c in sorted(taken) if c},
    )


def image_size(path: Path) -> tuple[int, int]:
    """Width and height as a browser shows them (EXIF rotation applied)."""
    with Image.open(path) as image:
        width, height = image.size
        rotated = image.getexif().get(EXIF_ORIENTATION, 1) >= 5
    return (height, width) if rotated else (width, height)


def open_upright(path: Path) -> Image.Image:
    """The picture as the labeller shows it (EXIF rotation applied), in RGB."""
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def images_in(root: Root, relative: str) -> list[str]:
    """Images directly in one folder, as paths relative to the root."""
    base = root.path.resolve()
    directory = resolve(root, relative)
    with os.scandir(directory) as entries:
        names = sorted(
            e.name
            for e in entries
            if not e.name.startswith(".") and e.is_file(follow_symlinks=False) and is_image(e.name)
        )
    return [(directory / name).relative_to(base).as_posix() for name in names]


def image_path(root: Root, relative: str) -> Path:
    """An image file under the root that may be opened."""
    path = resolve(root, relative)
    if not is_image(path.name) or not path.is_file():
        raise FileNotFoundError(relative)
    return path

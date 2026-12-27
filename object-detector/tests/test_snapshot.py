import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from src import folders
from src.ml import dataset
from src.ml.dataset import Split
from src.models import Box, ImageRecord


def picture(path: Path, seed: int) -> None:
    image = Image.new("RGB", (64, 48), "white")
    draw = ImageDraw.Draw(image)
    for i in range(6):
        x, y = (seed * 17 + i * 23) % 50, (seed * 29 + i * 11) % 36
        draw.rectangle((x, y, x + 12, y + 10), fill=((seed * 40) % 255, i * 40, 90))
    image.save(path)


def records(root: Path, count: int) -> list[ImageRecord]:
    (root / "set").mkdir(parents=True, exist_ok=True)
    found = []
    for number in range(count):
        picture(root / "set" / f"{number}.png", number)
        box = Box(class_name="cat", x=1, y=1, width=10, height=10)
        found.append(
            ImageRecord(
                id=number + 1,
                position=number,
                path=f"set/{number}.png",
                width=64,
                height=48,
                done=True,
                boxes=[box],
            )
        )
    return found


def take(tmp_path: Path, images: list[ImageRecord], excluded=()) -> dataset.Snapshot:
    root = folders.Root(path=tmp_path / "images", excluded=excluded)
    return dataset.snapshot(root, tmp_path / "data", 1, ["cat"], images)


def split_of(snapshot: dataset.Snapshot) -> dict[int, str]:
    return {
        image["id"]: split
        for split in Split
        if (snapshot.path / split / dataset.ANNOTATIONS).exists()
        for image in json.loads((snapshot.path / split / dataset.ANNOTATIONS).read_text())["images"]
    }


def test_every_split_gets_a_photo_and_nothing_changes_the_hash(tmp_path: Path) -> None:
    images = records(tmp_path / "images", 12)
    first = take(tmp_path, images)
    assert all(first.counts[s] for s in Split)
    assert take(tmp_path, images).hash == first.hash


def test_a_photo_keeps_its_split_and_changed_boxes_change_the_hash(tmp_path: Path) -> None:
    images = records(tmp_path / "images", 8)
    first = take(tmp_path, images[:6])
    second = take(tmp_path, images)
    assert all(split_of(second)[i] == s for i, s in split_of(first).items())
    moved = images[0].model_copy(update={"boxes": []})
    assert take(tmp_path, [moved, *images[1:]]).hash != second.hash


def test_copies_of_one_photo_share_a_split(tmp_path: Path) -> None:
    images = records(tmp_path / "images", 6)
    copy = tmp_path / "images" / "set" / "copy.png"
    copy.write_bytes((tmp_path / "images" / "set" / "3.png").read_bytes())
    images.append(images[3].model_copy(update={"id": 99, "path": "set/copy.png"}))
    splits = split_of(take(tmp_path, images))
    assert splits[99] == splits[4]


def test_unlabelled_photos_are_left_out_and_too_few_is_refused(tmp_path: Path) -> None:
    images = records(tmp_path / "images", 4)
    images[0] = images[0].model_copy(update={"done": False})
    assert sum(take(tmp_path, images).counts.values()) == 3
    with pytest.raises(ValueError, match="at least 3"):
        take(tmp_path, images[:3])


def test_an_excluded_photo_is_never_copied(tmp_path: Path) -> None:
    images = records(tmp_path / "images", 4)
    with pytest.raises(folders.OutsideRoot):
        take(tmp_path, images, excluded=("set",))

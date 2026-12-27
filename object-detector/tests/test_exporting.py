import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from src import exporting, folders
from src.models import Box, DatasetFormat, ImageRecord


def photo(path: Path, shade: int, orientation: int | None = None) -> None:
    """100x50, each shade with its own look, so they split apart."""
    image = Image.new("RGB", (100, 50))
    for x in range(100):
        for y in range(50):
            image.putpixel((x, y), ((x * shade) % 256, (y * shade * 3) % 256, shade * 20))
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    image.save(path, exif=exif)


def records(root: Path, count: int) -> list[ImageRecord]:
    found = []
    for n in range(count):
        photo(root / f"{n}.jpg", n + 1)
        box = Box(class_name="dog", x=10, y=5, width=20, height=10)
        found.append(
            ImageRecord(
                id=n + 1,
                position=n,
                path=f"{n}.jpg",
                width=100,
                height=50,
                done=True,
                boxes=[box] if n else [],
            )
        )
    return found


def written(root: Path, tmp_path: Path, format: DatasetFormat, images: list) -> zipfile.ZipFile:
    target = tmp_path / "out.zip"
    exporting.write(folders.Root(path=root), target, format, ["cat", 'dog: "big"', "dog"], images)
    return zipfile.ZipFile(target)


def test_yolo_has_a_label_file_beside_each_images_folder(tmp_path: Path) -> None:
    images = records(tmp_path, 10)

    archive = written(tmp_path, tmp_path, DatasetFormat.YOLO, images)

    names = archive.namelist()
    photos = sorted(n for n in names if n.startswith("images/"))
    assert len(photos) == 10
    for name in photos:
        label = name.replace("images/", "labels/").rsplit(".", 1)[0] + ".txt"
        assert label in names
    labels = {Path(n).stem: archive.read(n).decode() for n in names if n.startswith("labels/")}
    assert labels["1-0"] == ""  # labelled as having nothing in it
    assert labels["2-1"] == "2 0.200000 0.200000 0.200000 0.200000\n"
    data = archive.read("data.yaml").decode()
    assert "train: images/train\nval: images/val\ntest: images/test\n" in data
    assert '  0: "cat"\n  1: "dog: \\"big\\""\n' in data


def test_too_few_photos_for_a_validation_split_use_the_training_one(tmp_path: Path) -> None:
    archive = written(tmp_path, tmp_path, DatasetFormat.YOLO, records(tmp_path, 1))

    assert "val: images/train\n" in archive.read("data.yaml").decode()


def test_coco_has_each_splits_photos_and_their_annotations(tmp_path: Path) -> None:
    images = records(tmp_path, 10)

    archive = written(tmp_path, tmp_path, DatasetFormat.COCO, images)

    seen, boxes = [], 0
    for split in ("train", "valid", "test"):
        document = json.loads(archive.read(f"{split}/_annotations.coco.json"))
        for image in document["images"]:
            assert f"{split}/{image['file_name']}" in archive.namelist()
            seen.append(image["id"])
        boxes += len(document["annotations"])
    assert sorted(seen) == list(range(1, 11))
    assert boxes == 9


def test_a_rotated_photo_is_exported_upright(tmp_path: Path) -> None:
    photo(tmp_path / "turned.jpg", 1, orientation=6)  # shown as 50x100
    record = ImageRecord(
        id=1, position=0, path="turned.jpg", width=50, height=100, done=True, boxes=[]
    )

    archive = written(tmp_path, tmp_path, DatasetFormat.COCO, [record])

    with Image.open(io.BytesIO(archive.read("train/1-turned.jpg"))) as image:
        assert image.size == (50, 100)


def test_only_labelled_photos_are_downloaded(client: TestClient) -> None:
    made = client.post(
        "/api/projects", json={"name": "p", "folder": "pets", "classes": ["cat"]}
    ).json()
    url = f"/api/projects/{made['id']}"
    assert client.get(f"{url}/dataset?format=yolo").status_code == 422
    box = {"class_name": "cat", "x": 1, "y": 2, "width": 30, "height": 20}
    client.put(f"{url}/images/0", json={"boxes": [box], "done": True})

    response = client.get(f"{url}/dataset?format=yolo")

    assert response.headers["content-type"] == "application/zip"
    assert f'filename="project-{made["id"]}-yolo.zip"' in response.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert [n for n in names if n.startswith("images/")] == ["images/train/1-a.jpg"]
    assert client.get(f"{url}/dataset?format=voc").status_code == 422

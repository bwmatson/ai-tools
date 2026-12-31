import asyncio
import json
import tempfile
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from src.app import create_app
from src.db.database import Database, make_engine
from src.db.migrate import upgrade_head
from src.ml import filing
from src.ml.api import Api
from src.ml.settings import MlSettings
from src.settings import Settings


@pytest.fixture
def root(tmp_path: Path) -> Path:
    images = tmp_path / "images"
    (images / "pets" / "more").mkdir(parents=True)
    for name in ("pets/a.jpg", "pets/b.png", "pets/more/c.jpg"):
        Image.new("RGB", (100, 50)).save(images / name)
    (images / "pets" / "a.txt").write_text("general:cat, indoor")
    (images / "pets" / "b.tagger.json").write_text('{"tags": ["dog"]}')
    (tmp_path / "secret.jpg").write_bytes(b"outside")
    (images / "private" / "deeper").mkdir(parents=True)
    Image.new("RGB", (10, 10)).save(images / "private" / "deeper" / "x.jpg")
    return images


@cache
def migrated() -> bytes:
    """An empty database as the migrations leave it, made once."""

    async def migrate(path: Path) -> None:
        engine = make_engine(f"sqlite+aiosqlite:///{path}")
        await upgrade_head(engine)
        await engine.dispose()

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "empty.db"
        asyncio.run(migrate(path))
        return path.read_bytes()


def database(tmp_path: Path) -> Database:
    """The real repositories and migrations, on a throwaway SQLite file."""
    path = tmp_path / "test.db"
    path.write_bytes(migrated())
    return Database(make_engine(f"sqlite+aiosqlite:///{path}"))


@pytest.fixture
def client(root: Path, tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        images_root=root,
        excluded_folders="private",
        web_dir=root / "no-web",
        sam_dir=root / "no-model",
        allowed_hosts=["testserver"],
    )
    # As a context manager so every request runs on one event loop, as in the server.
    with TestClient(create_app(settings, database(tmp_path))) as client:
        yield client


class Labelling:
    """A project of a folder, a person labelling it and the worker writing."""

    def __init__(self, client: TestClient, root: Path, layout: str) -> None:
        self.client, self.root = client, root
        self.base = root / "set"
        self.photos = self.base / layout
        for name in ("a.jpg", "trip/b.jpg", "trip/c.jpg"):
            (self.photos / name).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (100, 50)).save(self.photos / name)
        (self.photos / "a.txt").write_text("cat, indoor")

    def start(self, folder: str = "set", **save_to: bool) -> dict:
        body = {
            "name": "p",
            "folder": folder,
            "classes": ["cat", "dog"],
            "save_to": {"db": True, **save_to},
        }
        made = self.client.post("/api/projects", json=body)
        assert made.status_code == 201, made.text
        self.url = f"/api/projects/{made.json()['id']}"
        return made.json()

    def save(self, position: int, *boxes: dict, done: bool = True) -> dict:
        body = {"boxes": list(boxes), "done": done}
        saved = self.client.put(f"{self.url}/images/{position}", json=body)
        assert saved.status_code == 200, saved.text
        return saved.json()

    def image(self, position: int) -> dict:
        return self.client.get(f"{self.url}/images/{position}").json()

    def write(self) -> bool:
        settings = MlSettings(OBJECT_DETECTOR_IMAGES_DIR=self.root, _env_file=None)
        return filing.write_files(settings, Api("", self.client))

    def files(self) -> dict[str, str]:
        """Everything in the folder but the photos."""
        return {
            path.relative_to(self.base).as_posix(): path.read_text()
            for path in self.base.rglob("*")
            if path.is_file() and path.suffix not in (".jpg", ".png")
        }

    def coco(self, name: str = "confirmed") -> dict[str, list]:
        found = json.loads((self.base / f"annotations/{name}.json").read_text())
        names = {row["id"]: row["name"] for row in found["categories"]}
        return {
            image["file_name"]: [
                (names[a["category_id"]], a["bbox"])
                for a in found["annotations"]
                if a["image_id"] == image["id"]
            ]
            for image in found["images"]
        }


@pytest.fixture(params=["", "images"], ids=["photos at the root", "photos in images"])
def work(request, client: TestClient, root: Path) -> Labelling:
    return Labelling(client, root, request.param)

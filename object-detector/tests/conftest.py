import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from src.app import create_app
from src.db.database import Database, make_engine
from src.db.migrate import upgrade_head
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


def database(tmp_path: Path) -> Database:
    """The real repositories and migrations, on a throwaway SQLite file."""
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    asyncio.run(upgrade_head(engine))
    return Database(engine)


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

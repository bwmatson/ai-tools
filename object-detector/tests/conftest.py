from pathlib import Path

import pytest
from fake_store import MemoryStore
from fastapi.testclient import TestClient
from PIL import Image
from src.app import create_app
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


@pytest.fixture
def client(root: Path) -> TestClient:
    settings = Settings(
        images_root=root,
        excluded_folders="private",
        web_dir=root / "no-web",
        allowed_hosts=["testserver"],
    )
    return TestClient(create_app(settings, MemoryStore()))

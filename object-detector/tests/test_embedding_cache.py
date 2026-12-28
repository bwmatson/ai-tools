from pathlib import Path

from PIL import Image
from src import folders
from src.ml.similar import Cache, rank


def test_embeddings_are_kept_in_the_dataset_and_redone_when_a_photo_changes(
    tmp_path: Path,
) -> None:
    (tmp_path / "pets").mkdir()
    for name, colour in [("a.jpg", "red"), ("b.jpg", "red"), ("c.jpg", "blue")]:
        Image.new("RGB", (8, 8), colour).save(tmp_path / "pets" / name)
    root = folders.Root(path=tmp_path, excluded=())
    embedded: list[str] = []

    def embed(paths: list[Path]) -> list[list[float]]:
        embedded.extend(p.name for p in paths)
        return [[1.0, 0.0] if p.name != "c.jpg" else [0.0, 1.0] for p in paths]

    def search() -> list[str]:
        found = rank(root, "pets", ["pets/a.jpg"], 10, Cache(root, "dinov2-base"), embed)
        return [match["path"] for match in found]

    assert search() == ["pets/b.jpg", "pets/c.jpg"]
    assert (tmp_path / "pets/.embeddings/dinov2-base/b.jpg.npz").is_file()
    # The hidden folder is not taken for part of the dataset.
    assert len(folders.images_under(root, "pets")) == 3

    embedded.clear()
    search()
    assert embedded == []

    Image.new("RGB", (9, 9), "green").save(tmp_path / "pets/b.jpg")
    search()
    assert embedded == ["b.jpg"]

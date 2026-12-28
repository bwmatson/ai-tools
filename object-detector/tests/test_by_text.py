from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError
from src import folders
from src.ml.by_text import rank_text
from src.ml.regions import side_by_side
from src.ml.vision.interfaces import TextMatcher
from src.models import SimilarParams


def test_photos_are_ranked_by_how_close_they_are_to_the_words(tmp_path: Path) -> None:
    (tmp_path / "pets").mkdir()
    for name, colour in (("cat.png", "red"), ("dog.png", "blue")):
        Image.new("RGB", (8, 8), colour).save(tmp_path / "pets" / name)
    root = folders.Root(path=tmp_path, excluded=())

    class Colours(TextMatcher):
        MODEL = "maker/colours"

        def embed(self, images):
            return [[1.0, 0.0] if i.getpixel((0, 0))[0] else [0.0, 1.0] for i in images]

        def embed_text(self, text):
            return [0.2, 0.9]

        def probability(self, likeness):
            return likeness / 2

    found = rank_text(root, "pets", "a puppy", 10, Colours())

    assert [m["path"] for m in found] == ["pets/dog.png", "pets/cat.png"]
    assert [m["probability"] for m in found] == [0.45, 0.1]
    assert (tmp_path / "pets/.embeddings/colours/cat.png.npz").is_file()


def test_a_search_needs_examples_words_or_both() -> None:
    assert SimilarParams(folder="pets", text="a puppy").examples == []
    with pytest.raises(ValidationError):
        SimilarParams(folder="pets")
    assert SimilarParams(folder="pets", examples=["pets/a.png"], text="a puppy").text


def test_with_both_kinds_of_search_each_photo_keeps_its_place_in_each() -> None:
    examples = [{"path": p, "score": s} for p, s in [("a", 0.9), ("b", 0.6), ("c", 0.1)]]
    # "x" is one of the examples: the words find it, the other ranking leaves it out.
    words = [{"path": p, "score": s} for p, s in [("x", 0.95), ("c", 0.9), ("a", 0.2), ("b", 0.1)]]

    found = side_by_side(examples, words)

    assert [(m["path"], m["by_words"], m["by_examples"]) for m in found] == [
        ("c", 0, 2),
        ("a", 1, 0),
        ("b", 2, 1),
    ]

import random

from src.ml import clue_benchmark
from src.ml.merge import Candidate


def document(photos: range) -> dict:
    """A cat on each photo, boxed at the left."""
    return {
        "images": [{"id": n} for n in photos],
        "annotations": [{"image_id": n, "category_id": 1, "bbox": [0, 0, 20, 20]} for n in photos],
        "categories": [{"id": 1, "name": "cat"}, {"id": 2, "name": "dog"}],
    }


def seen(cat: float, dog: float) -> list[Candidate]:
    """How sure the finder is of the cat, and of a dog that isn't there."""
    return [
        Candidate(class_name="cat", score=cat, x1=0, y1=0, x2=20, y2=20),
        Candidate(class_name="dog", score=dog, x1=50, y1=0, x2=70, y2=20),
    ]


THRESHOLDS = {"cat": 0.5, "dog": 0.5}


def compared(cat: float, dog: float) -> clue_benchmark.ClueResult:
    found = {n: seen(cat, dog) for n in range(40)}
    return clue_benchmark.compare(document(range(20)), document(range(20, 40)), found, THRESHOLDS)


def test_clues_help_when_what_is_there_is_seen_better() -> None:
    result = compared(cat=0.4, dog=0.1)
    assert result.without.f1 == 0 and result.helps
    # As little less sure as does it.
    assert result.share == 0.8
    assert result.clean.f1 == 1 and 0.5 < result.spoiled.recall < 0.9


def test_clues_stay_off_when_they_only_bring_what_is_not_there() -> None:
    result = compared(cat=0.9, dog=0.45)
    assert result.share == 1 and not result.helps
    assert result.without == result.clean == result.spoiled


def test_spoiled_labels_lack_some_and_have_wrong_ones() -> None:
    chance = random.Random(1)
    classes = [f"c{n}" for n in range(10)]
    spoiled = [clue_benchmark.spoil({"c0"}, classes, chance) for _ in range(2000)]
    assert 0.65 < sum("c0" in s for s in spoiled) / 2000 < 0.75
    assert 0.15 < sum(bool(s - {"c0"}) for s in spoiled) / 2000 < 0.25

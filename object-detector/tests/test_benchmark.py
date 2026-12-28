from pathlib import Path

import numpy as np
from src.ml import benchmark
from src.ml.merge import Candidate, Rule
from src.models import Box, ImageRecord


def record(n: int, done: bool = True, score: float | None = None) -> ImageRecord:
    box = Box(class_name="cat", x=0, y=0, width=20, height=20, score=score)
    return ImageRecord(
        id=n, position=n, path=f"{n}.jpg", width=100, height=100, done=done, boxes=[box]
    )


def photo(n: int, look: str) -> benchmark.Photo:
    return benchmark.Photo(record=record(n), path=Path(f"{n}.jpg"), look=look)


def test_only_photos_a_person_labelled_alone_are_used() -> None:
    images = [record(1), record(2, done=False), record(3, score=0.8)]

    assert [i.id for i in benchmark.usable(images)] == [1]


def test_copies_of_a_picture_stay_on_one_side() -> None:
    photos = [photo(n, look) for n, look in enumerate("aabbccdd")]

    choosing, judging = benchmark.halves(photos)

    assert len(choosing) == len(judging) == 4
    assert not {p.look for p in choosing} & {p.look for p in judging}


def test_the_rule_decides_what_is_predicted() -> None:
    document = benchmark.truth_of(["person", "cup"], [])
    document["images"] = [{"id": 1}]
    person = Candidate(class_name="person", score=0.9, x1=0, y1=0, x2=100, y2=300)
    cup = Candidate(class_name="cup", score=0.8, x1=40, y1=100, x2=60, y2=125)

    def kept(rule: Rule) -> int:
        return len(benchmark.predictions_of(document, {1: [person, cup]}, rule))

    assert (kept(Rule(across=None)), kept(Rule(across=0.7))) == (1, 2)


def test_neighbours_from_the_same_picture_do_not_count(monkeypatch) -> None:
    monkeypatch.setattr(benchmark, "NEIGHBOURS", 1)
    # Two copies of a cat, another cat a little further off, and a dog.
    vectors = np.array([[1, 0], [1, 0], [0.9, 0.1], [0, 1]], dtype=np.float32)
    looks, names = ["a", "a", "b", "c"], ["cat", "cat", "cat", "dog"]

    assert benchmark.nearest(vectors, looks)[:2].ravel().tolist() == [2, 2]
    assert benchmark.crop_agreement(vectors, looks, names) == {"cat": 1, "dog": 0}
    held = [{"cat"}, {"cat"}, {"cat"}, {"dog"}]
    assert benchmark.photo_agreement(vectors, looks, held) == 0.75

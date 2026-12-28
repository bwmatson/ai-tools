from src.ml.by_name import boxes_of
from src.ml.merge import Candidate


def candidate(name: str, score: float, x: float) -> Candidate:
    return Candidate(class_name=name, score=score, x1=x, y1=0, x2=x + 10, y2=10)


def test_one_suggestion_a_thing_under_the_surest_name() -> None:
    found = [candidate("fish", 0.4, 0), candidate("shark", 0.7, 1), candidate("fish", 0.5, 50)]

    boxes = boxes_of(found)

    assert [(b.class_name, b.x, b.suggested, b.score) for b in boxes] == [
        ("shark", 1, True, 0.7),
        ("fish", 50, True, 0.5),
    ]

from src.ml.merge import Candidate, Rule, best


def box(class_name: str, score: float, x1: float, y1: float, x2: float, y2: float) -> Candidate:
    return Candidate(class_name=class_name, score=score, x1=x1, y1=y1, x2=x2, y2=y2)


def test_one_thing_is_boxed_once_by_its_best_class() -> None:
    circle = box("circle", 0.95, 0, 0, 100, 100)
    square = box("square", 0.90, 5, 5, 105, 105)
    part = box("circle", 0.99 - 0.1, 20, 20, 50, 50)  # inside the circle
    around = box("square", 0.86, 0, 0, 400, 400)  # contains it
    apart = box("square", 0.88, 200, 200, 260, 260)

    found = best([square, part, around, apart, circle], limit=10)

    assert found == [circle, apart]


def test_the_number_of_boxes_is_limited_and_empty_ones_are_dropped() -> None:
    boxes = [box("a", 1 - i / 10, i * 20, 0, i * 20 + 10, 10) for i in range(5)]

    assert best([box("a", 2.0, 0, 0, 0, 0), *boxes], limit=2) == boxes[:2]


def test_an_object_of_another_class_inside_one_can_be_kept() -> None:
    person = box("person", 0.9, 0, 0, 100, 300)
    cup = box("cup", 0.8, 40, 100, 60, 125)
    twice = box("human", 0.7, 2, 2, 100, 300)  # the person under another name
    hand = box("person", 0.6, 10, 10, 40, 40)  # part of the person, same class

    assert best([person, cup, twice, hand], 10, Rule(across=0.7)) == [person, cup]
    assert best([person, cup], 10, Rule(across=None)) == [person]

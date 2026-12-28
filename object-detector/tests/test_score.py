import pytest
from src.ml.score import ENOUGH_BOXES, Prediction, best_thresholds, curves, score, together


def truth(boxes: dict[int, list[tuple[int, list[float]]]]) -> dict:
    """{image: [(category, box)]} as a COCO document of a cat (1) and a dog (2)."""
    annotations = [
        {"image_id": image, "category_id": category, "bbox": box, "area": box[2] * box[3]}
        for image, found in boxes.items()
        for category, box in found
    ]
    return {
        "images": [{"id": image, "width": 100, "height": 100} for image in boxes],
        "annotations": [{"id": n, "iscrowd": 0, **a} for n, a in enumerate(annotations, 1)],
        "categories": [{"id": 1, "name": "cat"}, {"id": 2, "name": "dog"}],
    }


def said(image: int, category: int, box: list[float], sure: float) -> Prediction:
    return Prediction(image_id=image, category_id=category, bbox=box, score=sure)


HERE, THERE = [0, 0, 20, 20], [50, 50, 20, 20]


def test_a_box_is_found_once_and_only_by_its_own_class() -> None:
    found = curves(
        truth({1: [(1, HERE)]}),
        [
            said(1, 1, HERE, 0.9),
            said(1, 1, [1, 1, 20, 20], 0.8),  # the same cat again
            said(1, 2, HERE, 0.95),  # not a dog
        ],
    )

    assert found[1].hits.tolist() == [True, False]
    assert found[2].hits.tolist() == [False]
    assert found[1].at(0.85) == (1, 1, 1)
    assert found[1].at(0.5)[:2] == (0.5, 1)


def test_the_best_threshold_leaves_out_the_wrong_boxes_below_it() -> None:
    images = {n: [(1, HERE)] for n in range(ENOUGH_BOXES)}
    right = [said(n, 1, HERE, 0.7) for n in images]
    wrong = [said(n, 1, THERE, 0.4) for n in images]

    assert best_thresholds(curves(truth(images), right + wrong))[1] == 0.7


def test_a_class_with_few_boxes_takes_the_threshold_of_all_of_them() -> None:
    images = {n: [(1, HERE)] for n in range(ENOUGH_BOXES)} | {99: [(2, HERE)]}
    found = curves(
        truth(images),
        [*(said(n, 1, HERE, 0.7) for n in range(ENOUGH_BOXES)), said(99, 2, HERE, 0.1)],
    )

    # 0.1 would find the one dog; it is no evidence of where dogs belong.
    assert best_thresholds(found)[2] == together(list(found.values())).best()
    assert found[2].best() == 0.1


def test_nothing_found_gives_a_usable_threshold() -> None:
    assert best_thresholds(curves(truth({1: [(1, HERE)]}), [])) == {1: 0.5, 2: 0.5}


def test_the_score_of_each_class() -> None:
    pytest.importorskip("pycocotools", reason="needs the ml extra")
    document = truth({1: [(1, HERE), (2, THERE)], 2: [(1, HERE)]})
    given = [said(1, 1, HERE, 0.9), said(2, 1, HERE, 0.6), said(7, 1, HERE, 0.9)]

    result = score(document, given, {"cat": 0.8})

    assert result.photos == 2
    assert result.classes["cat"].map50_95 == pytest.approx(1)
    assert (result.classes["cat"].precision, result.classes["cat"].recall) == (1, 0.5)
    # A dog that was never found counts against the model.
    assert (result.classes["dog"].map50, result.map50) == (0, pytest.approx(0.5))


def test_no_predictions_score_nothing() -> None:
    result = score(truth({1: [(1, HERE)]}), [])

    assert (result.map50_95, result.classes["cat"].map50) == (0, 0)
    assert result.classes["dog"].map50 is None  # there is no dog to find

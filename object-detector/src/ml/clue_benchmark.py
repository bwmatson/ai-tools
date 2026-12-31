"""Does looking harder for what a photo's labels name help, and how much harder?

Labels are made from the photos' own boxes: right and complete, and spoiled, as
labels in files are. The share of the usual confidence that does best with spoiled
ones on half the photos is judged on the other half. Plain Python: the finder has
run already."""

import random

from pydantic import BaseModel

from src.clues import Looked
from src.ml.by_name import boxes_of
from src.ml.merge import Candidate
from src.ml.score import Prediction, curves, together
from src.ml.sources import look_harder

# 1 is not looking harder. In this order, so that equals keep the least change.
SHARES = (1, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2)
# Of the true labels: how many are left out, and how many wrong ones are put in.
LEFT_OUT, WRONG = 0.3, 0.2
# Spoiling is chance, so it is done several times over.
DRAWS = 5


class Rates(BaseModel):
    precision: float
    recall: float
    f1: float


class ClueResult(BaseModel):
    share: float
    # On the half the share was not chosen on.
    without: Rates
    clean: Rates
    spoiled: Rates

    @property
    def helps(self) -> bool:
        return self.share < 1 and self.spoiled.f1 > self.without.f1


def spoil(labels: set[str], classes: list[str], chance: random.Random) -> set[str]:
    """The labels with some left out and some wrong ones put in."""
    others = sorted(set(classes) - labels)
    kept = {name for name in sorted(labels) if chance.random() >= LEFT_OUT}
    wrong = {chance.choice(others) for _ in labels if others and chance.random() < WRONG}
    return kept | wrong


def suggested(
    found: list[Candidate], looked: Looked, thresholds: dict[str, float], share: float
) -> list:
    """What a run would suggest on one photo (as `Source.find`)."""
    boxes = boxes_of([c for c in found if c.score >= thresholds[c.class_name]])
    if share == 1:
        return boxes
    return boxes + look_harder(found, boxes, looked.wanted, thresholds, share)


def rates(
    truth: dict,
    found: dict[int, list[Candidate]],
    labels: list[dict[int, set[str]]],
    thresholds: dict[str, float],
    share: float,
) -> Rates:
    """Over every box of every class; the mean over the sets of `labels`."""
    category = {c["name"]: c["id"] for c in truth["categories"]}
    each = []
    for by_photo in labels:
        predictions = [
            Prediction(
                image_id=image["id"],
                category_id=category[box.class_name],
                bbox=[box.x, box.y, box.width, box.height],
                score=min(box.score, 1),
            )
            for image in truth["images"]
            for box in suggested(
                found[image["id"]],
                Looked(wanted=sorted(by_photo[image["id"]])),
                thresholds,
                share,
            )
        ]
        each.append(together(list(curves(truth, predictions).values())).at(0))
    precision, recall, f1 = (sum(values) / len(each) for values in zip(*each, strict=True))
    return Rates(precision=precision, recall=recall, f1=f1)


def compare(
    learn: dict, test: dict, found: dict[int, list[Candidate]], thresholds: dict[str, float]
) -> ClueResult:
    """`learn` and `test` are COCO documents of the two halves."""
    names = {c["id"]: c["name"] for c in learn["categories"]}
    classes = list(names.values())
    true: dict[int, set[str]] = {i["id"]: set() for i in [*learn["images"], *test["images"]]}
    for row in [*learn["annotations"], *test["annotations"]]:
        true[row["image_id"]].add(names[row["category_id"]])
    chance = random.Random(0)
    spoiled = [
        {i: spoil(labels, classes, chance) for i, labels in true.items()} for _ in range(DRAWS)
    ]
    share = max(SHARES, key=lambda s: rates(learn, found, spoiled, thresholds, s).f1)
    return ClueResult(
        share=share,
        without=rates(test, found, [true], thresholds, 1),
        clean=rates(test, found, [true], thresholds, share),
        spoiled=rates(test, found, spoiled, thresholds, share),
    )

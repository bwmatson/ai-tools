"""How good predictions are, with no model involved: COCO mean average precision,
and the confidence at which each class is best used."""

import contextlib
import io
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

# How much a prediction must overlap a labelled box to have found it.
FOUND_AT = 0.5
# A class with fewer labelled boxes than this has too few to choose its own threshold.
ENOUGH_BOXES = 20


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    image_id: int
    category_id: int
    bbox: list[float] = Field(min_length=4, max_length=4)
    score: float = Field(ge=0, le=1)


class ClassScore(BaseModel):
    model_config = ConfigDict(frozen=True)

    # Labelled boxes of the class: few make every number beside it unsteady.
    boxes: int
    # None when the class has no labelled box to find.
    map50_95: float | None = None
    map50: float | None = None
    # What the class gives when only predictions at least this sure are used.
    threshold: float
    precision: float
    recall: float
    f1: float


class Score(BaseModel):
    model_config = ConfigDict(frozen=True)

    map50_95: float
    map50: float
    photos: int = 0
    # By class name.
    classes: dict[str, ClassScore] = {}

    @property
    def thresholds(self) -> dict[str, float]:
        """Each class's; none when there are too few boxes to tell."""
        if sum(found.boxes for found in self.classes.values()) < ENOUGH_BOXES:
            return {}
        return {name: found.threshold for name, found in self.classes.items()}


class Curve(BaseModel, arbitrary_types_allowed=True):
    """Every prediction of a class, surest first, and whether it found a labelled box."""

    model_config = ConfigDict(frozen=True)

    scores: np.ndarray
    hits: np.ndarray
    boxes: int

    def at(self, threshold: float) -> tuple[float, float, float]:
        """Precision, recall and F1 using predictions at least this sure."""
        used = self.scores >= threshold
        return _rates(int(self.hits[used].sum()), int(used.sum()), self.boxes)

    def best(self) -> float | None:
        """The threshold with the highest F1; the higher one of equals. None when
        nothing was found at any."""
        if not self.boxes or not self.hits.any():
            return None
        found = np.cumsum(self.hits)
        f1 = 2 * found / (np.arange(1, len(found) + 1) + self.boxes)
        # Predictions of one score stand or fall together: only the last counts.
        last = np.append(self.scores[1:] != self.scores[:-1], True)
        return float(self.scores[int(np.argmax(np.where(last, f1, -1)))])


def _rates(hits: int, used: int, boxes: int) -> tuple[float, float, float]:
    precision = hits / used if used else 0.0
    recall = hits / boxes if boxes else 0.0
    both = precision + recall
    return precision, recall, 2 * precision * recall / both if both else 0.0


def overlap(a: list[float], b: list[float]) -> float:
    """Intersection over union of two boxes given as x, y, width, height."""
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    shared = max(width, 0) * max(height, 0)
    union = a[2] * a[3] + b[2] * b[3] - shared
    return shared / union if union > 0 else 0.0


def curves(truth: dict, predictions: list[Prediction]) -> dict[int, Curve]:
    """Each category's curve. A labelled box is found once, by the surest
    prediction that covers it; others over it are wrong."""
    wanted: dict[tuple[int, int], list[list[float]]] = defaultdict(list)
    for annotation in truth["annotations"]:
        wanted[annotation["image_id"], annotation["category_id"]].append(annotation["bbox"])
    by_category: dict[int, list[Prediction]] = defaultdict(list)
    for prediction in predictions:
        by_category[prediction.category_id].append(prediction)
    result = {}
    for category in truth["categories"]:
        key = category["id"]
        ordered = sorted(by_category[key], key=lambda p: -p.score)
        taken: set[tuple[int, int]] = set()
        hits = []
        for prediction in ordered:
            image = prediction.image_id
            free = [
                (overlap(prediction.bbox, box), index)
                for index, box in enumerate(wanted.get((image, key), []))
                if (image, index) not in taken
            ]
            most, index = max(free, default=(0.0, -1))
            hits.append(most >= FOUND_AT)
            if hits[-1]:
                taken.add((image, index))
        result[key] = Curve(
            scores=np.array([p.score for p in ordered], dtype=float),
            hits=np.array(hits, dtype=bool),
            boxes=sum(len(b) for (_, category_id), b in wanted.items() if category_id == key),
        )
    return result


def together(found: list[Curve]) -> Curve:
    """All the classes as one: what a single threshold for everything does."""
    scores = np.concatenate([c.scores for c in found]) if found else np.array([])
    hits = np.concatenate([c.hits for c in found]) if found else np.array([], dtype=bool)
    order = np.argsort(-scores, kind="stable")
    return Curve(scores=scores[order], hits=hits[order], boxes=sum(c.boxes for c in found))


def best_thresholds(found: dict[int, Curve], otherwise: float = 0.5) -> dict[int, float]:
    """The confidence giving each category its best F1. One with too few boxes to
    tell takes the best for all of them together."""
    shared = together(list(found.values())).best()
    shared = otherwise if shared is None else shared
    chosen = {}
    for key, curve in found.items():
        own = curve.best() if curve.boxes >= ENOUGH_BOXES else None
        chosen[key] = shared if own is None else own
    return chosen


def _average_precision(truth_data: dict, found: list[Prediction]) -> tuple[dict, float, float]:
    """COCO's own numbers: by category (over 0.50-0.95, at 0.50), then overall."""
    if not found or not truth_data["annotations"]:
        return {}, 0.0, 0.0
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    with contextlib.redirect_stdout(io.StringIO()):
        truth = COCO()
        truth.dataset = {"info": {}, "licenses": [], **truth_data}
        truth.createIndex()
        run = COCOeval(truth, truth.loadRes([p.model_dump() for p in found]), "bbox")
        run.evaluate()
        run.accumulate()
        run.summarize()
    # Overlap, recall, category, size of object (0: any), boxes allowed (-1: most).
    precision = run.eval["precision"][:, :, :, 0, -1]
    by_category = {}
    for index, key in enumerate(run.params.catIds):
        own = precision[:, :, index]
        if (own > -1).any():  # -1 stands for no labelled box
            by_category[key] = (float(own.mean()), float(own[0].mean()))
    return by_category, max(float(run.stats[0]), 0.0), max(float(run.stats[1]), 0.0)


def score(
    annotations: Path | dict,
    predictions: list[Prediction],
    thresholds: dict[str, float] | None = None,
) -> Score:
    """`annotations` is a COCO document or its file. Precision and recall are at
    `thresholds`, or, for a class without one, at the best found on these same
    photos (which flatters it: choose them on other photos)."""
    truth = annotations if isinstance(annotations, dict) else json.loads(annotations.read_text())
    ids = {image["id"] for image in truth["images"]}
    names = {category["id"]: category["name"] for category in truth["categories"]}
    found = [p for p in predictions if p.image_id in ids and p.category_id in names]
    by_category, map50_95, map50 = _average_precision(truth, found)

    drawn = curves(truth, found)
    chosen = best_thresholds(drawn)
    classes = {}
    for key, curve in drawn.items():
        threshold = (thresholds or {}).get(names[key], chosen[key])
        precision, recall, f1 = curve.at(threshold)
        # A labelled class with no prediction at all scored nothing, not "unknown".
        missed = (0.0, 0.0) if curve.boxes else (None, None)
        average = by_category.get(key, missed)
        classes[names[key]] = ClassScore(
            boxes=curve.boxes,
            map50_95=average[0],
            map50=average[1],
            threshold=threshold,
            precision=precision,
            recall=recall,
            f1=f1,
        )
    return Score(map50_95=map50_95, map50=map50, photos=len(ids), classes=classes)

"""`object-detector-ml benchmark`: which models and settings do best on a project's
own labels. It only reads the project; the numbers are printed and written to
`data/benchmarks/`.

Finders (class name to boxes) get their thresholds from half of the photos and are
scored on the other half. Embedders are scored by whether a labelled object's
nearest neighbours, on other photos, are of its class.
"""

import json
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict

from src import coco, folders
from src.folders import open_upright
from src.ml import vision
from src.ml.api import Api
from src.ml.by_name import MOST_BOXES
from src.ml.clue_benchmark import compare as compare_clues
from src.ml.dataset import look
from src.ml.gpu import Gpu
from src.ml.merge import RULE, Candidate, Rule, best
from src.ml.regions import embed_crops
from src.ml.score import Prediction, Score, curves, score, together
from src.ml.settings import MlSettings
from src.ml.similar import BATCH
from src.models import Embedder, Finder, ImageRecord

# Below this a finder's boxes are noise, and very many.
FLOOR = 0.05
NEIGHBOURS = 10
RULES = {
    "one box a thing, whatever class": Rule(overlap=0.3, inside=0.6, across=None),
    "across classes over 0.7": Rule(overlap=0.3, inside=0.6, across=0.7),
    "across classes over 0.9": Rule(overlap=0.3, inside=0.6, across=0.9),
    "in use: overlap 0.5, inside 0.8, across 0.7": RULE,
    "crowds: overlap 0.7, inside 0.9, across 0.7": Rule(overlap=0.7, inside=0.9, across=0.7),
}


class Photo(BaseModel, arbitrary_types_allowed=True):
    model_config = ConfigDict(frozen=True)

    record: ImageRecord
    path: Path
    # Equal for copies of one picture, which must not be on both sides.
    look: str


class FinderResult(BaseModel):
    finder: Finder
    rule: str
    # With the threshold each finder has now, the best single one, and one a class.
    fixed: Score
    fixed_f1: float
    single: float
    single_f1: float
    by_class: Score
    by_class_f1: float


def usable(images: list[ImageRecord]) -> list[ImageRecord]:
    """Labelled photos whose boxes a person drew. A scored box may have been a
    model's suggestion, and would favour that model."""
    return [i for i in images if i.usable and i.width and all(b.score is None for b in i.boxes)]


def halves(photos: list[Photo]) -> tuple[list[Photo], list[Photo]]:
    """Two halves that share no picture."""
    looks = sorted({p.look for p in photos})
    first = set(looks[::2])
    return [p for p in photos if p.look in first], [p for p in photos if p.look not in first]


def truth_of(classes: list[str], photos: list[Photo]) -> dict:
    return coco.document(classes, [(p.record, p.path.name) for p in photos])


def predictions_of(truth: dict, found: dict[int, list[Candidate]], rule: Rule) -> list[Prediction]:
    category = {c["name"]: c["id"] for c in truth["categories"]}
    return [
        Prediction(
            image_id=image["id"],
            category_id=category[c.class_name],
            bbox=[c.x1, c.y1, c.x2 - c.x1, c.y2 - c.y1],
            score=c.score,
        )
        for image in truth["images"]
        for c in best(found[image["id"]], 10 * MOST_BOXES, rule)
    ]


def overall_f1(truth: dict, predictions: list[Prediction], thresholds: dict[str, float]) -> float:
    """F1 over every box of every class, at the given thresholds."""
    names = {c["id"]: c["name"] for c in truth["categories"]}
    kept = [p for p in predictions if p.score >= thresholds[names[p.category_id]]]
    return together(list(curves(truth, kept).values())).at(0)[2]


def compare_rules(
    finder: Finder,
    classes: list[str],
    choosing: list[Photo],
    judging: list[Photo],
    found: dict[int, list[Candidate]],
    today: float,
) -> list[FinderResult]:
    """`today` is the threshold the finder is used with now."""
    results = []
    learn, test = truth_of(classes, choosing), truth_of(classes, judging)
    for name, rule in RULES.items():
        seen, unseen = predictions_of(learn, found, rule), predictions_of(test, found, rule)
        own = score(learn, seen).thresholds
        single = together(list(curves(learn, seen).values())).best() or today
        fixed = dict.fromkeys(classes, today)
        results.append(
            FinderResult(
                finder=finder,
                rule=name,
                fixed=score(test, unseen, fixed),
                fixed_f1=overall_f1(test, unseen, fixed),
                single=single,
                single_f1=overall_f1(test, unseen, dict.fromkeys(classes, single)),
                by_class=score(test, unseen, own),
                by_class_f1=overall_f1(test, unseen, own),
            )
        )
    return results


def nearest(vectors: np.ndarray, groups: list[str]) -> np.ndarray:
    """Each row's most alike rows, none from its own group."""
    likeness = vectors @ vectors.T
    group = np.asarray(groups)
    likeness[group[:, None] == group[None, :]] = -np.inf
    return np.argsort(-likeness, axis=1)[:, :NEIGHBOURS]


def crop_agreement(vectors: np.ndarray, looks: list[str], names: list[str]) -> dict[str, float]:
    """By class: how many of an object's nearest neighbours are of its class."""
    kinds = np.asarray(names)
    same = (kinds[nearest(vectors, looks)] == kinds[:, None]).mean(axis=1)
    return {name: float(same[kinds == name].mean()) for name in sorted(set(names))}


def photo_agreement(vectors: np.ndarray, looks: list[str], held: list[set[str]]) -> float:
    """How alike the classes on a photo and on its nearest neighbours are, 0 to 1."""
    near = nearest(vectors, looks)
    return float(
        np.mean(
            [
                len(own & held[other]) / len(own | held[other])
                for own, row in zip(held, near, strict=True)
                for other in row
                if own | held[other]
            ]
        )
    )


def run(
    settings: MlSettings,
    gpu: Gpu,
    project_id: int,
    finders: list[Finder],
    embedders: list[Embedder],
    limit: int,
    say: Callable[[str], None] = print,
) -> Path:
    api = Api(settings.api_url)
    project = api.project(project_id)
    root = folders.Root(path=settings.images_root, excluded=settings.excluded)
    records = usable(api.images(project_id))
    # Spread over the folder, not its first photos.
    step = max(len(records) / limit, 1)
    records = [records[int(i * step)] for i in range(min(limit, len(records)))]
    photos = []
    for record in records:
        path = folders.image_path(root, record.path)
        photos.append(Photo(record=record, path=path, look=look(path)))
    say(
        f"{len(photos)} labelled photos of {project.name}, {len({p.look for p in photos})} distinct"
    )

    report: dict = {"project": project_id, "photos": len(photos), "finders": [], "embedders": []}
    with gpu.exclusive():
        gpu.acquire(settings.infer_free_mib, purpose="benchmark")
        for finder in finders:
            report["finders"] += _finder(finder, project.classes, photos, say)
        for embedder in embedders:
            report["embedders"].append(_embedder(embedder, photos, say))
    out = settings.data_dir / "benchmarks" / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    say(f"\nwritten to {out}")
    return out


def _measured_gpu() -> Callable[[], int]:
    """Start measuring; the result says the most memory used since, in MiB."""
    import torch

    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    return lambda: torch.cuda.max_memory_reserved() // 2**20


def _finder(finder: Finder, classes: list[str], photos: list[Photo], say) -> list[dict]:
    used = _measured_gpu()
    model = vision.finder(finder, {name: name for name in classes})
    found, started = {}, time.monotonic()
    for photo in photos:
        found[photo.record.id] = model.candidates(open_upright(photo.path), FLOOR)
    cost = {"seconds_a_photo": (time.monotonic() - started) / len(photos), "peak_mib": used()}
    say(
        f"\n{finder}: {cost['seconds_a_photo']:.2f} s a photo, {cost['peak_mib']} MiB at most\n"
        f"{'F1 at':>50} {'today':>7} {'single':>7} {'by class':>8}   mAP50"
    )
    rows = compare_rules(finder, classes, *halves(photos), found, model.THRESHOLD)
    for row in rows:
        say(
            f"{row.rule:>50} {row.fixed_f1:7.3f} {row.single_f1:7.3f} {row.by_class_f1:8.3f}"
            f"   {row.by_class.map50:.3f}   (single: {row.single:.2f})"
        )
    top = max(rows, key=lambda r: r.by_class_f1)
    learn, test = (truth_of(classes, half) for half in halves(photos))
    clues = compare_clues(learn, test, found, dict.fromkeys(classes, model.THRESHOLD))
    say(
        f"looking harder for labelled classes, from {clues.share} of the threshold: "
        f"{'helps' if clues.helps else 'does not help'}\n"
        f"{'':>20} precision  recall     F1"
    )
    for name, r in (
        ("without labels", clues.without),
        ("right labels", clues.clean),
        ("spoiled labels", clues.spoiled),
    ):
        say(f"{name:>20} {r.precision:9.3f} {r.recall:7.3f} {r.f1:6.3f}")
    say(f"with '{top.rule}', by class:")
    for name, own in top.by_class.classes.items():
        say(
            f"{name:>14} boxes {own.boxes:4} threshold {own.threshold:.2f} precision "
            f"{own.precision:.2f} recall {own.recall:.2f} F1 {own.f1:.2f} AP50 {own.map50 or 0:.2f}"
        )
    more = {**cost, "clues": clues.model_dump(mode="json")}
    return [{**row.model_dump(mode="json"), **more} for row in rows]


def _embedder(embedder: Embedder, photos: list[Photo], say) -> dict:
    used = _measured_gpu()
    embed = vision.embedder(embedder).embed
    crops, looks, names = [], [], []
    started = time.monotonic()
    for photo in photos:
        if boxes := photo.record.boxes:
            corners = [(b.x, b.y, b.x + b.width, b.y + b.height) for b in boxes]
            crops.append(embed_crops(open_upright(photo.path), corners, embed))
            looks += [photo.look] * len(boxes)
            names += [b.class_name for b in boxes]
    by_class = crop_agreement(np.concatenate(crops), looks, names)
    whole = []
    for start in range(0, len(photos), BATCH):
        whole += embed([open_upright(p.path) for p in photos[start : start + BATCH]])
    held = [{b.class_name for b in p.record.boxes} for p in photos]
    result = {
        "embedder": embedder.value,
        "crops_same_class": float(np.mean(list(by_class.values()))),
        "by_class": by_class,
        "photos_alike": photo_agreement(
            np.asarray(whole, dtype=np.float32), [p.look for p in photos], held
        ),
        "seconds": time.monotonic() - started,
        "peak_mib": used(),
    }
    counts: Counter = Counter(names)
    detail = ", ".join(f"{name} {by_class[name]:.2f} ({counts[name]})" for name in by_class)
    say(
        f"\n{embedder}: {result['crops_same_class']:.3f} of an object's {NEIGHBOURS} nearest are "
        f"of its class ({detail}); photos alike {result['photos_alike']:.3f}; "
        f"{result['peak_mib']} MiB at most"
    )
    return result

"""Ranking a folder's photos by whether any part of them looks like what was boxed
on the examples: OWLv2 proposes the parts, DINOv2 compares them."""

from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict

from src import folders
from src.ml.similar import BATCH, Cache, open_upright, stamp_of

PROPOSER = "google/owlv2-base-patch16-ensemble"
CACHE_AS = "owlv2-dinov2-regions"
PROPOSALS = 50
OVERLAP = 0.7
MARGIN = 0.05

# x1, y1, x2, y2 in the pixels of the upright photo.
Corners = tuple[float, float, float, float]
Propose = Callable[[Image.Image], list[Corners]]
EmbedImages = Callable[[list[Image.Image]], list[list[float]]]


class Regions(BaseModel, arbitrary_types_allowed=True):
    model_config = ConfigDict(frozen=True)

    boxes: np.ndarray  # (n, 4) corners
    vectors: np.ndarray  # (n, size), each of length one


def distinct(boxes: list[Corners], most: int = PROPOSALS) -> list[Corners]:
    """The first `most` boxes, best first, that are not nearly one already taken."""
    taken: list[Corners] = []
    for box in boxes:
        if box[2] - box[0] < 8 or box[3] - box[1] < 8:
            continue
        if all(_overlap(box, other) < OVERLAP for other in taken):
            taken.append(box)
            if len(taken) == most:
                break
    return taken


def _overlap(a: Corners, b: Corners) -> float:
    width = max(min(a[2], b[2]) - max(a[0], b[0]), 0)
    height = max(min(a[3], b[3]) - max(a[1], b[1]), 0)
    shared = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared
    return shared / union if union > 0 else 0.0


def owlv2_proposals() -> Propose:
    """The boxes OWLv2 thinks most likely to hold an object, of whatever kind."""
    import torch
    from transformers import Owlv2ForObjectDetection, Owlv2Processor

    processor = Owlv2Processor.from_pretrained(PROPOSER)
    model = Owlv2ForObjectDetection.from_pretrained(PROPOSER).to("cuda").eval()

    def propose(image: Image.Image) -> list[Corners]:
        pixels = processor(images=image, return_tensors="pt").to("cuda")["pixel_values"]
        with torch.no_grad():
            feature_map = model.image_embedder(pixel_values=pixels)[0]
            features = feature_map.flatten(1, 2)
            scores = model.objectness_predictor(features)[0]
            found = model.box_predictor(features, feature_map)[0]
        # Twice as many as are kept: many of the best overlap.
        best = scores.topk(min(PROPOSALS * 4, len(scores))).indices
        # OWLv2 pads pictures to a square before resizing.
        width, height = image.size
        side = max(width, height)
        boxes = [
            (
                max((cx - w / 2) * side, 0),
                max((cy - h / 2) * side, 0),
                min((cx + w / 2) * side, width),
                min((cy + h / 2) * side, height),
            )
            for cx, cy, w, h in found[best].tolist()
        ]
        return distinct(boxes)

    return propose


def crop(image: Image.Image, box: Corners) -> Image.Image:
    """The box with a little around it, on a square so it is not stretched."""
    x1, y1, x2, y2 = box
    pad = max(x2 - x1, y2 - y1) * MARGIN
    part = image.crop(
        (
            int(max(x1 - pad, 0)),
            int(max(y1 - pad, 0)),
            int(min(x2 + pad, image.width)),
            int(min(y2 + pad, image.height)),
        )
    )
    side = max(part.size)
    square = Image.new("RGB", (side, side), (128, 128, 128))
    square.paste(part, ((side - part.width) // 2, (side - part.height) // 2))
    return square


def embed_crops(image: Image.Image, boxes: list[Corners], embed: EmbedImages) -> np.ndarray:
    found = []
    for start in range(0, len(boxes), BATCH):
        found += embed([crop(image, box) for box in boxes[start : start + BATCH]])
    return np.asarray(found, dtype=np.float32)


def regions_of(
    root: folders.Root, relative: str, cache: Cache, propose: Propose, embed: EmbedImages
) -> Regions | None:
    """A photo's parts and their vectors, or None if it can't be read."""
    try:
        path: Path = folders.image_path(root, relative)
        stamp = stamp_of(path)
        if kept := cache.load(relative, stamp):
            return Regions(boxes=kept["boxes"], vectors=kept["vectors"])
        image = open_upright(path)
    except (OSError, folders.OutsideRoot):
        return None
    boxes = propose(image) or [(0, 0, image.width, image.height)]
    found = Regions(
        boxes=np.asarray(boxes, dtype=np.float32),
        vectors=embed_crops(image, boxes, embed).astype(np.float16),
    )
    cache.save(relative, stamp, boxes=found.boxes, vectors=found.vectors)
    return found


def rank_regions(
    root: folders.Root,
    folder: str,
    examples: dict[str, list[tuple[float, float, float, float]]],
    limit: int,
    cache: Cache,
    propose: Propose,
    embed: EmbedImages,
    looked: Callable[[int, int], None] | None = None,
    skip: tuple[str, ...] = (),
) -> list[dict]:
    """The folder's images, best matching part first. `examples` maps a photo to
    the boxes on it (x, y, width, height); photos among them or in `skip` are
    left out of the result."""
    wanted = []
    for relative, boxes in examples.items():
        try:
            image = open_upright(folders.image_path(root, relative))
        except (OSError, folders.OutsideRoot):
            continue
        corners = [(x, y, x + w, y + h) for x, y, w, h in boxes]
        wanted.append(embed_crops(image, corners, embed))
    if not wanted:
        raise ValueError("none of the boxed examples could be read")
    query = np.concatenate(wanted)

    candidates = [p for p in folders.images_under(root, folder) if p not in {*examples, *skip}]
    scored = []
    for done, relative in enumerate(candidates, 1):
        if found := regions_of(root, relative, cache, propose, embed):
            likeness = (found.vectors.astype(np.float32) @ query.T).max(axis=1)
            best = int(likeness.argmax())
            x1, y1, x2, y2 = (float(v) for v in found.boxes[best])
            box = [x1, y1, x2 - x1, y2 - y1]
            scored.append((float(likeness[best]), relative, box))
        if looked and (done % 10 == 0 or done == len(candidates)):
            looked(done, len(candidates))
    scored.sort(reverse=True)
    return [{"path": p, "score": round(s, 4), "box": b} for s, p, b in scored[:limit]]


def _standard(found: list[dict]) -> dict[str, float]:
    """Each score in terms of its ranking's own spread, so two can be compared."""
    scores = np.asarray([match["score"] for match in found])
    spread = float(scores.std()) or 1.0
    return {m["path"]: (m["score"] - float(scores.mean())) / spread for m in found}


def mixed(by_region: list[dict], by_photo: list[dict], limit: int) -> list[dict]:
    """Both rankings' scores, weighted equally. Both must hold every candidate."""
    if not by_region or not by_photo:
        return (by_region or by_photo)[:limit]
    region, photo = _standard(by_region), _standard(by_photo)
    both = [
        {**match, "score": round((region[match["path"]] + photo[match["path"]]) / 2, 4)}
        for match in by_region
        if match["path"] in photo
    ]
    return sorted(both, key=lambda match: (-match["score"], match["path"]))[:limit]


def side_by_side(by_examples: list[dict], by_words: list[dict]) -> list[dict]:
    """The photos both rankings hold, each with its place in each. The page decides
    whether a photo must be high in one or in both, so nothing is combined here."""
    place = {match["path"]: rank for rank, match in enumerate(by_examples)}
    held = [match for match in by_words if match["path"] in place]
    return [
        {**match, "by_words": rank, "by_examples": place[match["path"]]}
        for rank, match in enumerate(held)
    ]

"""Which photos to label next: those that would teach a model most. It needs no
GPU itself: it is given what the models said."""

import numpy as np

from src.models import Box

# Picking each photo against all the others gets slow, and nobody labels this many
# before asking again; the rest are ordered by how new they are, all at once.
PICKED = 1000
# With a champion, the photos are taken in this many groups, the least sure first.
GROUPS = 3


def doubt(predicted: list[tuple[Box, float]], thresholds: dict[str, float]) -> float:
    """How undecided a model is about a photo, 0 to 1: its closest call. One it sees
    nothing in is not in doubt."""
    calls = [
        1 - abs(score - limit) / max(limit, 1 - limit)
        for box, score in predicted
        if (limit := thresholds.get(box.class_name))
    ]
    return max(calls, default=0.0)


def farthest_first(vectors: np.ndarray, known: np.ndarray) -> list[int]:
    """Each time, the photo least like all known ones and those picked before it, so
    near copies come last. Vectors are of length one."""
    if not len(vectors):
        return []
    if len(known):
        nearest = (vectors @ known.T).max(axis=1)
    else:
        # Nothing is known: begin with the most ordinary photo.
        nearest = -(vectors @ vectors.mean(axis=0))
    left = np.ones(len(vectors), dtype=bool)
    order = []
    for _ in range(min(PICKED, len(vectors))):
        pick = int(np.argmin(np.where(left, nearest, np.inf)))
        order.append(pick)
        left[pick] = False
        likeness = vectors @ vectors[pick]
        nearest = np.maximum(nearest, likeness) if len(known) or len(order) > 1 else likeness
    rest = np.flatnonzero(left)
    return order + [int(i) for i in rest[np.argsort(nearest[rest], kind="stable")]]


def order(
    vectors: dict[str, np.ndarray], labelled: list[np.ndarray], doubts: dict[str, float] | None
) -> list[str]:
    """The photos in `vectors`, the most useful to label first. Without `doubts`
    (no champion) only how different they are counts."""
    names = list(vectors)
    known = np.asarray(labelled, dtype=np.float32)
    if doubts is None:
        groups = [names]
    else:
        ranked = sorted(names, key=lambda name: -doubts.get(name, 0))
        groups = [list(group) for group in np.array_split(np.asarray(ranked, dtype=object), GROUPS)]
    result: list[str] = []
    for group in groups:
        if not group:
            continue
        own = np.asarray([vectors[name] for name in group], dtype=np.float32)
        result += [group[i] for i in farthest_first(own, known)]
        # The next group should differ from this one too.
        known = np.concatenate([known, own]) if len(known) else own
    return result

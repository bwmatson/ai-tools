"""Choosing among overlapping candidate boxes. Plain Python, so it tests without a GPU."""

from pydantic import BaseModel, ConfigDict

MAX_OVERLAP = 0.3
MAX_INSIDE = 0.6


class Candidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    class_name: str
    score: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def area(self) -> float:
        return max(self.x2 - self.x1, 0) * max(self.y2 - self.y1, 0)

    def shared(self, other: "Candidate") -> float:
        width = min(self.x2, other.x2) - max(self.x1, other.x1)
        height = min(self.y2, other.y2) - max(self.y1, other.y1)
        return max(width, 0) * max(height, 0)


def same_thing(a: Candidate, b: Candidate) -> bool:
    """Do two boxes overlap much, or does one sit mostly inside the other?"""
    shared = a.shared(b)
    if not shared:
        return False
    overlap = shared / (a.area + b.area - shared)
    return overlap > MAX_OVERLAP or shared / min(a.area, b.area) > MAX_INSIDE


def confidence(wanted: Candidate, predictions: list[Candidate]) -> float:
    """How sure the model is of `wanted`: its surest prediction of that class
    mostly over the same place, or nothing."""
    scores = [0.0]
    for found in predictions:
        shared = wanted.shared(found)
        if found.class_name == wanted.class_name and shared:
            if shared / (wanted.area + found.area - shared) >= 0.5:
                scores.append(found.score)
    return max(scores)


def best(candidates: list[Candidate], limit: int) -> list[Candidate]:
    """The highest scoring first, each thing once, whatever class claimed it."""
    kept: list[Candidate] = []
    for candidate in sorted(candidates, key=lambda c: -c.score):
        if len(kept) >= limit:
            break
        if candidate.area and not any(same_thing(candidate, other) for other in kept):
            kept.append(candidate)
    return kept

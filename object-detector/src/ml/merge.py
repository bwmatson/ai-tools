"""Choosing among overlapping candidate boxes. Plain Python, so it tests without a GPU."""

from pydantic import BaseModel, ConfigDict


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

    def overlap(self, other: "Candidate") -> float:
        """Intersection over union."""
        shared = self.shared(other)
        return shared / (self.area + other.area - shared) if shared else 0.0


class Rule(BaseModel):
    """When two boxes are taken to be one thing. The defaults did best, by a little,
    on 160 aquarium photos (`object-detector-ml benchmark`)."""

    model_config = ConfigDict(frozen=True)

    # They overlap by more than this, or one is inside the other by more than that.
    overlap: float = 0.5
    inside: float = 0.8
    # For two boxes of different classes, only an overlap above this counts, so a
    # cup held by a person is kept. None treats them like boxes of one class.
    across: float | None = 0.7

    def same_thing(self, a: Candidate, b: Candidate) -> bool:
        shared = a.shared(b)
        if not shared:
            return False
        if self.across is not None and a.class_name != b.class_name:
            return a.overlap(b) > self.across
        return a.overlap(b) > self.overlap or shared / min(a.area, b.area) > self.inside


RULE = Rule()


def confidence(wanted: Candidate, predictions: list[Candidate]) -> float:
    """How sure the model is of `wanted`: its surest prediction of that class
    mostly over the same place, or nothing."""
    scores = [
        found.score
        for found in predictions
        if found.class_name == wanted.class_name and wanted.overlap(found) >= 0.5
    ]
    return max(scores, default=0.0)


def best(candidates: list[Candidate], limit: int, rule: Rule = RULE) -> list[Candidate]:
    """The highest scoring first, each thing once."""
    kept: list[Candidate] = []
    for candidate in sorted(candidates, key=lambda c: -c.score):
        if len(kept) >= limit:
            break
        if candidate.area and not any(rule.same_thing(candidate, other) for other in kept):
            kept.append(candidate)
    return kept

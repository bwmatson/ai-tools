"""Where suggested boxes come from: the project's champion, or, before there is
one, a model that searches for each class by its description."""

import hashlib
import json
from abc import ABC, abstractmethod
from pathlib import Path

from src.clues import Looked
from src.ml import vision
from src.ml.by_name import boxes_of
from src.ml.detector import Detector
from src.ml.merge import RULE, Candidate
from src.ml.similar import open_upright
from src.models import Box, ClassHint, Finder

# For a champion registered without thresholds of its own.
CHAMPION_THRESHOLD = 0.4


def _surest_free(
    found: list[Candidate], name: str, least: float, there: list[Candidate]
) -> Candidate | None:
    """The surest candidate of the class, at least `least` sure, where nothing is."""
    for c in sorted(found, key=lambda c: -c.score):
        if c.class_name != name or c.x2 - c.x1 < 4 or c.y2 - c.y1 < 4:
            continue
        if c.score < least:
            break
        if not any(RULE.same_thing(c, other) for other in there):
            return c
    return None


def look_harder(
    found: list[Candidate],
    boxes: list[Box],
    wanted: list[str],
    thresholds: dict[str, float],
    share: float,
) -> list[Box]:
    """For each class in `wanted` with no box, its surest candidate at least `share`
    of its threshold sure, if nothing is boxed there. One only: a label says
    something is there, not how much."""
    more: list[Box] = []
    for name in wanted:
        if name not in thresholds or any(b.class_name == name for b in boxes):
            continue
        there = [candidate(b) for b in [*boxes, *more]]
        if c := _surest_free(found, name, share * thresholds[name], there):
            more.append(suggestion(c).model_copy(update={"from_label": True}))
    return more


class Source(ABC):
    # Whose confidences these are, which is what a person's thresholds belong to:
    # another model, or another version, is sure on a scale of its own.
    key: str
    # For the job's page.
    label: str
    thresholds: dict[str, float]
    # Without one given for this run alone.
    usual: dict[str, float]
    # How much less sure it may be of a class the photo's labels name.
    share: float = 1

    def _settle(
        self,
        classes: list[str],
        hints: dict[str, ClassHint],
        own: dict[str, float],
        override: float | None,
    ) -> None:
        """Each class's threshold: this run's, else the person's, else the model's."""
        self.usual = {
            name: hints.get(name, ClassHint()).thresholds.get(self.key) or own[name]
            for name in classes
        }
        self.thresholds = {name: override or usual for name, usual in self.usual.items()}

    @property
    def signature(self) -> str:
        """Changes with anything that would make a photo's suggestions differ."""
        said = json.dumps([self.words, self.thresholds], sort_keys=True)
        return f"{self.key} {hashlib.sha256(said.encode()).hexdigest()[:12]}"

    def signature_for(self, looked: Looked) -> str:
        """The signature, with what this photo's labels change."""
        wanted = looked.wanted if self.share < 1 else []
        if not wanted and not looked.absent:
            return self.signature
        said = json.dumps([wanted and self.share, wanted, looked.absent])
        return f"{self.signature} {hashlib.sha256(said.encode()).hexdigest()[:8]}"

    @property
    def words(self) -> dict[str, str]:
        return {}

    @abstractmethod
    def candidates(self, path: Path, floor: float) -> list[Candidate]:
        """Everything the model is at least `floor` sure of."""

    @abstractmethod
    def boxes(self, found: list[Candidate]) -> list[Box]:
        """Suggestions from candidates, each thing once."""

    def floor(self, wanted: list[str]) -> float:
        """The least confidence of use, with these classes looked harder for."""
        lower = [self.share * self.thresholds[name] for name in wanted if name in self.thresholds]
        return min([*self.thresholds.values(), *lower], default=1)

    def find(self, path: Path, looked: Looked = Looked()) -> list[Box]:  # noqa: B008 - frozen
        found = [
            c
            for c in self.candidates(path, self.floor(looked.wanted))
            if c.class_name not in looked.absent
        ]
        boxes = self.boxes([c for c in found if c.score >= self.thresholds.get(c.class_name, 2)])
        if self.share == 1:
            return boxes
        return boxes + look_harder(found, boxes, looked.wanted, self.thresholds, self.share)


class ByName(Source):
    def __init__(
        self,
        finder: Finder,
        classes: list[str],
        hints: dict[str, ClassHint],
        override: float | None = None,
    ) -> None:
        self.key, self.label = finder.value, f"{finder}, by class name"
        # A description left empty is the class's name.
        self._words = {name: hints.get(name, ClassHint()).prompt or name for name in classes}
        self.model = vision.finder(finder, self._words)
        self._settle(classes, hints, dict.fromkeys(classes, self.model.THRESHOLD), override)

    @property
    def words(self) -> dict[str, str]:
        return self._words

    def candidates(self, path: Path, floor: float) -> list[Candidate]:
        return self.model.candidates(open_upright(path), floor)

    def boxes(self, found: list[Candidate]) -> list[Box]:
        return boxes_of(found)


def candidate(box: Box, score: float = 0) -> Candidate:
    return Candidate(
        class_name=box.class_name,
        score=score,
        x1=box.x,
        y1=box.y,
        x2=box.x + box.width,
        y2=box.y + box.height,
    )


def suggestion(found: Candidate) -> Box:
    return Box(
        class_name=found.class_name,
        x=found.x1,
        y=found.y1,
        width=found.x2 - found.x1,
        height=found.y2 - found.y1,
        suggested=True,
        score=found.score,
    )


class Champion(Source):
    def __init__(
        self,
        version: str,
        detector: Detector,
        thresholds: dict[str, float],
        classes: list[str],
        hints: dict[str, ClassHint],
        override: float | None = None,
    ) -> None:
        self.key, self.label = f"champion-{version}", f"champion (version {version})"
        self.detector = detector
        # A class added since it was trained is one it can't find.
        known = [name for name in classes if name in detector.classes]
        own = {name: thresholds.get(name, CHAMPION_THRESHOLD) for name in known}
        self._settle(known, hints, own, override)

    def candidates(self, path: Path, floor: float) -> list[Candidate]:
        found = self.detector.find(path, floor)
        return [candidate(b, score) for b, score in found if b.class_name in self.thresholds]

    def boxes(self, found: list[Candidate]) -> list[Box]:
        # It was trained to box each thing once.
        return [suggestion(c) for c in found]

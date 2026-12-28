"""Suggested boxes before there is a trained model: one that knows words searches
for each class by its name.

A class name it can't picture finds nothing. Looking for things like the boxed
examples was tried instead, and couldn't tell a right region from a wrong one on
real photos.
"""

from pathlib import Path

from src.ml import vision
from src.ml.merge import Candidate, best
from src.ml.similar import open_upright
from src.models import Box, Finder

MOST_BOXES = 30


def boxes_of(found: list[Candidate]) -> list[Box]:
    """One suggestion a thing, under whichever name the model is surest of."""
    return [
        Box(
            class_name=c.class_name,
            x=c.x1,
            y=c.y1,
            width=c.x2 - c.x1,
            height=c.y2 - c.y1,
            suggested=True,
            score=c.score,
        )
        for c in best(found, MOST_BOXES)
        if c.x2 - c.x1 >= 4 and c.y2 - c.y1 >= 4
    ]


class NameFinder:
    def __init__(self, classes: list[str], finder: Finder) -> None:
        self.model = vision.finder(finder, {name: name for name in classes})

    def find(self, path: Path) -> list[Box]:
        return boxes_of(self.model.candidates(open_upright(path), self.model.THRESHOLD))

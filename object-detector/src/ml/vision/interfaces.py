"""What each kind of pretrained model does for the rest of the code. An
implementation loads its weights when made, onto the GPU, and needs nothing more."""

from abc import ABC, abstractmethod
from typing import ClassVar

from PIL import Image

from src.ml.merge import Candidate

# x1, y1, x2, y2 in the pixels of the upright photo.
Corners = tuple[float, float, float, float]
Vector = list[float]


class Pretrained(ABC):
    # Its name on Hugging Face.
    MODEL: ClassVar[str]

    @property
    def key(self) -> str:
        """Names what it computed where that is kept: results of two models never mix."""
        return self.MODEL.split("/")[-1]


class BoxFinder(Pretrained):
    """Boxes the things that words describe."""

    # How sure it must be, unless told otherwise. Two models' scores don't compare.
    THRESHOLD: ClassVar[float]

    @abstractmethod
    def __init__(self, words: dict[str, str]) -> None:
        """`words` is {class: its description}."""

    @abstractmethod
    def candidates(self, image: Image.Image, floor: float) -> list[Candidate]:
        """Everything it is at least `floor` sure of, overlapping or not."""


class ImageEmbedder(Pretrained):
    """Turns pictures into vectors that are close when the pictures look alike."""

    @abstractmethod
    def embed(self, images: list[Image.Image]) -> list[Vector]:
        """One vector a picture, each of length one."""


class TextMatcher(ImageEmbedder):
    """Puts pictures and words in one space, so words can be looked for."""

    @abstractmethod
    def embed_text(self, text: str) -> Vector:
        """Of length one."""

    @abstractmethod
    def probability(self, likeness: float) -> float:
        """How likely words fit a picture, from the product of their vectors."""


class RegionProposer(Pretrained):
    """Finds the parts of a photo that look like things, of whatever kind."""

    @abstractmethod
    def propose(self, image: Image.Image) -> list[Corners]:
        """The likeliest first; they may overlap."""


def within(name: str, score: float, corners: Corners, size: tuple[int, int]) -> Candidate:
    """A candidate cut to the edges of a photo of this width and height."""
    (x1, y1, x2, y2), (width, height) = corners, size
    return Candidate(
        class_name=name,
        score=score,
        x1=max(x1, 0),
        y1=max(y1, 0),
        x2=min(x2, width),
        y2=min(y2, height),
    )

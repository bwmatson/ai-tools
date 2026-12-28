"""The pretrained models, behind interfaces (`interfaces.py`), each in a file of its own.

Everything else asks for a job to be done (`finder`, `embedder`, `matcher`,
`proposer`) by naming one of the enums in `src/models.py`; which one is used is a
setting (`src/ml/settings.py`). To add a model: a name in its enum, a class
implementing the interface, and a line in the table here.

Classes are named by where they are, not imported, so that looking one up needs
neither torch nor the others' packages.
"""

from enum import StrEnum
from importlib import import_module
from typing import Any

from src.ml.vision.interfaces import BoxFinder, ImageEmbedder, RegionProposer, TextMatcher
from src.models import Embedder, Finder, Matcher, Proposer

FINDERS = {Finder.OWLV2: "owlv2:Owlv2Finder", Finder.SAM3: "sam3:Sam3Finder"}
EMBEDDERS = {Embedder.DINOV2: "dino:Dinov2", Embedder.DINOV3: "dino:Dinov3"}
MATCHERS = {Matcher.SIGLIP2: "siglip2:Siglip2"}
PROPOSERS = {Proposer.OWLV2: "owlv2:Owlv2Proposer"}


def _class(table: dict[Any, str], name: StrEnum) -> Any:
    module, _, kind = table[name].partition(":")
    return getattr(import_module(f"{__name__}.{module}"), kind)


def finder(name: Finder, words: dict[str, str]) -> BoxFinder:
    """`words` says what to look for: {class: its description}."""
    return _class(FINDERS, name)(words)


def embedder(name: Embedder) -> ImageEmbedder:
    return _class(EMBEDDERS, name)()


def matcher(name: Matcher) -> TextMatcher:
    return _class(MATCHERS, name)()


def proposer(name: Proposer) -> RegionProposer:
    return _class(PROPOSERS, name)()

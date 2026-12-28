import ast
from pathlib import Path

import pytest
from src.ml import vision
from src.ml.regions import cache_key
from src.ml.vision.interfaces import ImageEmbedder, RegionProposer
from src.models import Embedder, Finder, Matcher, Proposer

PACKAGE = Path(vision.__file__).parent


@pytest.mark.parametrize(
    ("names", "table"),
    [
        (Finder, vision.FINDERS),
        (Embedder, vision.EMBEDDERS),
        (Matcher, vision.MATCHERS),
        (Proposer, vision.PROPOSERS),
    ],
)
def test_every_model_named_has_a_class(names, table) -> None:
    assert set(table) == set(names)
    for place in table.values():
        module, _, kind = place.partition(":")
        # Read, not imported: CI has no torch.
        tree = ast.parse((PACKAGE / f"{module}.py").read_text())
        assert kind in {node.name for node in tree.body if isinstance(node, ast.ClassDef)}


def test_every_class_is_complete() -> None:
    pytest.importorskip("transformers", reason="needs the ml extra")
    for table in (vision.FINDERS, vision.EMBEDDERS, vision.MATCHERS, vision.PROPOSERS):
        for name in table:
            assert not vision._class(table, name).__abstractmethods__


def test_what_two_models_computed_is_kept_apart() -> None:
    class Proposes(RegionProposer):
        MODEL = "maker/proposes"

        def propose(self, image):
            return []

    class Old(ImageEmbedder):
        MODEL = "maker/old"

        def embed(self, images):
            return []

    class New(Old):
        MODEL = "maker/new"

    assert cache_key(Proposes(), Old()) == "proposes-old-regions"
    assert cache_key(Proposes(), New()) == "proposes-new-regions"

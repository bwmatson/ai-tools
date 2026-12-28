"""Ranking a folder's photos by how well they match a few words. It goes by
meaning, so a synonym or a description finds what an exact label would miss."""

from collections.abc import Callable

from src import folders
from src.ml.similar import Cache, by_path, vectors
from src.ml.vision.interfaces import TextMatcher


def rank_text(
    root: folders.Root,
    folder: str,
    text: str,
    limit: int,
    matcher: TextMatcher,
    looked: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """The folder's images, the best match for the words first."""
    wanted = matcher.embed_text(text)
    paths = folders.images_under(root, folder)
    found = vectors(root, paths, Cache(root, matcher.key), by_path(matcher.embed), looked)
    scored = sorted(
        ((sum(a * b for a, b in zip(v, wanted, strict=True)), p) for p, v in found.items()),
        reverse=True,
    )
    return [
        {"path": p, "score": round(s, 4), "probability": float(f"{matcher.probability(s):.3g}")}
        for s, p in scored[:limit]
    ]

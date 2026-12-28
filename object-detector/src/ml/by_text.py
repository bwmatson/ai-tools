"""Ranking a folder's photos by how well they match a few words (SigLIP 2). It goes
by meaning, so a synonym or a description finds what an exact label would miss."""

import math
from collections.abc import Callable
from pathlib import Path

from src import folders
from src.ml.similar import Cache, Embed, open_upright, vectors

MODEL = "google/siglip2-base-patch16-224"
# The wording the model's maker uses to compare a name with pictures.
PROMPT = "a photo of {}."

EmbedText = Callable[[str], list[float]]
# The model's own probability that words fit a photo, from how alike their vectors are.
Odds = Callable[[float], float]


def siglip2() -> tuple[Embed, EmbedText, Odds]:
    """Photos and words as vectors in one space, each of length one."""
    import torch
    from transformers import AutoModel, AutoProcessor

    processor = AutoProcessor.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL).to("cuda").eval()

    def unit(output) -> list[list[float]]:
        # Newer transformers wrap the pooled vectors in an output object.
        pooled = getattr(output, "pooler_output", output)
        return torch.nn.functional.normalize(pooled, dim=-1).cpu().tolist()

    def images(paths: list[Path]) -> list[list[float]]:
        inputs = processor(images=[open_upright(p) for p in paths], return_tensors="pt")
        with torch.no_grad():
            return unit(model.get_image_features(**inputs.to("cuda")))

    def words(text: str) -> list[float]:
        # The model was trained on text padded to this length.
        inputs = processor(
            text=[PROMPT.format(text.lower())],
            padding="max_length",
            max_length=64,
            truncation=True,
            return_tensors="pt",
        )
        with torch.no_grad():
            return unit(model.get_text_features(**inputs.to("cuda")))[0]

    scale, bias = float(model.logit_scale.exp()), float(model.logit_bias)

    def odds(likeness: float) -> float:
        return 1 / (1 + math.exp(-(likeness * scale + bias)))

    return images, words, odds


def rank_text(
    root: folders.Root,
    folder: str,
    text: str,
    limit: int,
    cache: Cache,
    images: Embed,
    words: EmbedText,
    odds: Odds,
    looked: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """The folder's images, the best match for the words first."""
    wanted = words(text)
    found = vectors(root, folders.images_under(root, folder), cache, images, looked)
    scored = sorted(
        ((sum(a * b for a, b in zip(v, wanted, strict=True)), p) for p, v in found.items()),
        reverse=True,
    )
    return [
        {"path": p, "score": round(s, 4), "probability": float(f"{odds(s):.3g}")}
        for s, p in scored[:limit]
    ]

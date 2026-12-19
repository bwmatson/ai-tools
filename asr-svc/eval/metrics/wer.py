"""Word error rate with `jiwer`, after one named, versioned normalizer."""

import re
from collections.abc import Sequence

import jiwer
from pydantic import BaseModel, ConfigDict

from .buckets import Bucket, bucket_name

NORMALIZER_NAME = "lowercase-strip-punctuation-keep-apostrophes"
NORMALIZER_VERSION = "1"

_NOT_WORD_CHARS = re.compile(r"[^\w\s']|_")


def normalize(text: str) -> str:
    """Lowercase, punctuation removed (apostrophes kept), whitespace collapsed, numerals as is."""
    return " ".join(_NOT_WORD_CHARS.sub(" ", text.lower()).split())


class WerClip(BaseModel):
    """One clip's texts. No `reference` means the set has no transcript for it."""

    model_config = ConfigDict(frozen=True)

    reference: str | None
    hypothesis: str
    duration_s: float


class WerCell(BaseModel):
    """Corpus WER: `errors` over `words` reference words, as a ratio (0.1 is 10%)."""

    model_config = ConfigDict(frozen=True)

    wer: float
    errors: int
    words: int
    clips: int


class WerReport(BaseModel):
    """`overall` and `by_bucket` are absent when no clip had a reference transcript."""

    model_config = ConfigDict(frozen=True)

    normalizer_name: str
    normalizer_version: str
    overall: WerCell | None
    by_bucket: dict[str, WerCell]


def clip_errors(reference: str, hypothesis: str) -> tuple[int, int]:
    """(errors, reference words) after normalizing; (0, 0) when the reference has no words."""
    ref = normalize(reference)
    if not ref:
        return 0, 0
    out = jiwer.process_words(ref, normalize(hypothesis))
    return out.substitutions + out.deletions + out.insertions, len(ref.split())


def _cell(counts: Sequence[tuple[int, int]]) -> WerCell | None:
    words = sum(w for _, w in counts)
    if not words:
        return None
    errors = sum(e for e, _ in counts)
    return WerCell(wer=errors / words, errors=errors, words=words, clips=len(counts))


def compute_wer(clips: Sequence[WerClip], buckets: Sequence[Bucket]) -> WerReport:
    """WER of the set and of each duration bucket that holds a clip with a reference."""
    grouped: dict[str, list[tuple[int, int]]] = {}
    everything: list[tuple[int, int]] = []
    for clip in clips:
        if clip.reference is None:
            continue
        counts = clip_errors(clip.reference, clip.hypothesis)
        if not counts[1]:
            continue
        everything.append(counts)
        name = bucket_name(buckets, clip.duration_s)
        if name is not None:
            grouped.setdefault(name, []).append(counts)
    by_bucket = {name: cell for name, g in grouped.items() if (cell := _cell(g)) is not None}
    return WerReport(
        normalizer_name=NORMALIZER_NAME,
        normalizer_version=NORMALIZER_VERSION,
        overall=_cell(everything),
        by_bucket=by_bucket,
    )

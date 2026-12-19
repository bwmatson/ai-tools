"""Streaming against the file route, clip by clip: WER, DER and speakers found."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from .der import Turn, clip_der
from .wer import clip_errors

# Differences below this are float noise, not one route being worse.
_EPSILON = 1e-9


class ClipPair(BaseModel):
    """Both routes' results for one clip. The DER inputs (all of `reference_turns`,
    `streaming_turns`, `file_turns`, `duration_s`) and the speaker counts (all of
    `true_speakers`, `streaming_speakers`, `file_speakers`) are optional: a clip lacking
    a group is left out of that measure."""

    model_config = ConfigDict(frozen=True)

    reference_text: str
    streaming_text: str
    file_text: str
    reference_turns: list[Turn] | None = None
    streaming_turns: list[Turn] | None = None
    file_turns: list[Turn] | None = None
    duration_s: float | None = None
    true_speakers: int | None = None
    streaming_speakers: int | None = None
    file_speakers: int | None = None


class Comparison(BaseModel):
    """Differences are streaming minus file. WER and DER are ratios (0.1 is ten percentage
    points); the speakers difference is of absolute errors in speakers. A mean is absent when
    no clip had the inputs."""

    model_config = ConfigDict(frozen=True)

    clips: int
    mean_wer_difference: float
    streaming_worse: int
    mean_der_difference: float | None = None
    der_streaming_worse: int = 0
    mean_speakers_error_difference: float | None = None
    speakers_streaming_worse: int = 0


def _wer(reference: str, hypothesis: str) -> float:
    errors, words = clip_errors(reference, hypothesis)
    return errors / words if words else 0.0


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _worse(differences: Sequence[float]) -> int:
    return sum(1 for d in differences if d > _EPSILON)


def _der_difference(pair: ClipPair) -> float | None:
    if (
        pair.reference_turns is None
        or pair.streaming_turns is None
        or pair.file_turns is None
        or pair.duration_s is None
    ):
        return None
    streaming = clip_der(pair.reference_turns, pair.streaming_turns, pair.duration_s)
    file = clip_der(pair.reference_turns, pair.file_turns, pair.duration_s)
    return streaming - file


def _speakers_difference(pair: ClipPair) -> float | None:
    if pair.true_speakers is None or pair.streaming_speakers is None or pair.file_speakers is None:
        return None
    return abs(pair.streaming_speakers - pair.true_speakers) - abs(
        pair.file_speakers - pair.true_speakers
    )


def compare_routes(pairs: Sequence[ClipPair]) -> Comparison:
    """Per-clip WER, DER and speakers-found differences, their means, and the clips where
    streaming is worse on each."""
    wer = [
        _wer(p.reference_text, p.streaming_text) - _wer(p.reference_text, p.file_text)
        for p in pairs
    ]
    der = [d for p in pairs if (d := _der_difference(p)) is not None]
    speakers = [d for p in pairs if (d := _speakers_difference(p)) is not None]
    return Comparison(
        clips=len(pairs),
        mean_wer_difference=_mean(wer) or 0.0,
        streaming_worse=_worse(wer),
        mean_der_difference=_mean(der),
        der_streaming_worse=_worse(der),
        mean_speakers_error_difference=_mean(speakers),
        speakers_streaming_worse=_worse(speakers),
    )

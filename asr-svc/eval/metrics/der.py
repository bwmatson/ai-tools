"""Diarization error rate with `pyannote.metrics`: collar, overlap scored, optimal label mapping."""

from collections import defaultdict
from collections.abc import Sequence

from ai_tools_shared.models.asr import FinalEvent, RelabelEvent, VerboseTranscriptionResponse
from pyannote.core import Annotation, Segment, Timeline
from pyannote.metrics.diarization import DiarizationErrorRate
from pydantic import BaseModel, ConfigDict

from ..clients.stream import StreamResult
from .buckets import Bucket, bucket_name

# `pyannote.metrics` takes the collar as the total width removed around each reference
# boundary: 0.5 is 0.25 s each side.
COLLAR = 0.5
_COMPONENTS = ("total", "confusion", "missed detection", "false alarm")


class Turn(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: float
    end: float
    speaker: str


class DerClip(BaseModel):
    """`duration_s` is the (cropped) clip's length, `n_speakers` the true count; `first_emitted`
    is the streaming hypothesis on labels as first sent, absent for the file route."""

    model_config = ConfigDict(frozen=True)

    reference: list[Turn]
    hypothesis: list[Turn]
    first_emitted: list[Turn] | None = None
    duration_s: float
    n_speakers: int


class DerCell(BaseModel):
    """Shares of the reference speech the collar leaves (0.1 is 10%)."""

    model_config = ConfigDict(frozen=True)

    der: float
    missed: float
    false_alarm: float
    confusion: float
    reference_s: float
    clips: int


class DerReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    collar_each_side_s: float
    overlap_scored: bool
    overall: DerCell
    first_emitted: DerCell | None
    by_speaker_count: dict[str, DerCell]
    by_length: dict[str, DerCell]


def turns_from_stream(result: StreamResult, *, apply_relabels: bool) -> list[Turn]:
    """The `final` intervals and labels, with every `relabel` applied or, for the
    first-emitted hypothesis, ignored."""
    finals = [t.event for t in result.events if isinstance(t.event, FinalEvent)]
    labels = {f.id: f.speaker for f in finals}
    if apply_relabels:
        for timed in result.events:
            event = timed.event
            if isinstance(event, RelabelEvent) and event.event_id in labels:
                labels[event.event_id] = event.speaker
    return [Turn(start=f.start, end=f.end, speaker=labels[f.id]) for f in finals]


def turns_from_segments(response: VerboseTranscriptionResponse) -> list[Turn]:
    """The file route's segments."""
    return [Turn(start=s.start, end=s.end, speaker=s.speaker) for s in response.segments]


def speakers_in_segments(response: VerboseTranscriptionResponse) -> int:
    """Speakers found by the file route: the distinct labels of its segments."""
    return len({s.speaker for s in response.segments})


def _annotation(turns: Sequence[Turn]) -> Annotation:
    annotation = Annotation()
    for track, turn in enumerate(turns):
        if turn.end > turn.start:
            annotation[Segment(turn.start, turn.end), track] = turn.speaker
    return annotation


def _components(
    reference: Sequence[Turn], hypothesis: Sequence[Turn], duration_s: float
) -> dict[str, float]:
    metric = DiarizationErrorRate(collar=COLLAR, skip_overlap=False)
    uem = Timeline([Segment(0, duration_s)])
    detail = metric(_annotation(reference), _annotation(hypothesis), uem=uem, detailed=True)
    return {name: float(detail[name]) for name in _COMPONENTS}


def _cell(parts: Sequence[dict[str, float]]) -> DerCell:
    total = {name: sum(p[name] for p in parts) for name in _COMPONENTS}
    reference_s = total["total"]

    def share(name: str) -> float:
        return total[name] / reference_s if reference_s else 0.0

    missed, false_alarm, confusion = (
        share("missed detection"),
        share("false alarm"),
        share("confusion"),
    )
    return DerCell(
        der=missed + false_alarm + confusion,
        missed=missed,
        false_alarm=false_alarm,
        confusion=confusion,
        reference_s=reference_s,
        clips=len(parts),
    )


def clip_der(reference: Sequence[Turn], hypothesis: Sequence[Turn], duration_s: float) -> float:
    """One clip's DER as a ratio of the reference speech the collar leaves."""
    return _cell([_components(reference, hypothesis, duration_s)]).der


def compute_der(
    clips: Sequence[DerClip],
    speaker_buckets: Sequence[Bucket],
    length_buckets: Sequence[Bucket],
) -> DerReport:
    """DER of the set, grouped by true speaker count and by clip length in seconds."""
    settled = [_components(c.reference, c.hypothesis, c.duration_s) for c in clips]
    first = [
        _components(c.reference, c.first_emitted, c.duration_s)
        for c in clips
        if c.first_emitted is not None
    ]
    by_speakers: dict[str, list[dict[str, float]]] = defaultdict(list)
    by_length: dict[str, list[dict[str, float]]] = defaultdict(list)
    for clip, parts in zip(clips, settled, strict=True):
        if (name := bucket_name(speaker_buckets, clip.n_speakers)) is not None:
            by_speakers[name].append(parts)
        if (name := bucket_name(length_buckets, clip.duration_s)) is not None:
            by_length[name].append(parts)
    return DerReport(
        collar_each_side_s=COLLAR / 2,
        overlap_scored=True,
        overall=_cell(settled),
        first_emitted=_cell(first) if first else None,
        by_speaker_count={k: _cell(v) for k, v in by_speakers.items()},
        by_length={k: _cell(v) for k, v in by_length.items()},
    )

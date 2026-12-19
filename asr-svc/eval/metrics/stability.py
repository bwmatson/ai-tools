"""Label stability over the stream: `relabel` events and how late they arrive."""

from collections.abc import Sequence

from ai_tools_shared.models.asr import FinalEvent, RelabelEvent
from pydantic import BaseModel, ConfigDict

from ..clients.stream import StreamResult
from .stats import percentile


class Spread(BaseModel):
    model_config = ConfigDict(frozen=True)

    median: float
    p95: float
    maximum: float


class Stability(BaseModel):
    """`lateness_s` is audio seconds from a relabelled final's end to its relabel's arrival;
    absent when nothing was relabelled."""

    model_config = ConfigDict(frozen=True)

    relabels_per_clip: list[int]
    share_relabelled: float
    lateness_s: Spread | None


def stability(results: Sequence[StreamResult]) -> Stability:
    """Over the clips of one condition; `share_relabelled` is of all their finals."""
    per_clip: list[int] = []
    lateness: list[float] = []
    finals_total = 0
    relabelled_total = 0
    for result in results:
        ends = {t.event.id: t.event.end for t in result.events if isinstance(t.event, FinalEvent)}
        relabelled: set[int] = set()
        count = 0
        for timed in result.events:
            event = timed.event
            if isinstance(event, RelabelEvent) and event.event_id in ends:
                count += 1
                relabelled.add(event.event_id)
                lateness.append(timed.audio_s - ends[event.event_id])
        per_clip.append(count)
        finals_total += len(ends)
        relabelled_total += len(relabelled)
    spread = (
        Spread(
            median=percentile(lateness, 50),
            p95=percentile(lateness, 95),
            maximum=max(lateness),
        )
        if lateness
        else None
    )
    return Stability(
        relabels_per_clip=per_clip,
        share_relabelled=relabelled_total / finals_total if finals_total else 0.0,
        lateness_s=spread,
    )

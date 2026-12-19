"""Final latency, the file route's real-time factor and the streaming tail."""

import math
from collections.abc import Sequence

from ai_tools_shared.models.asr import DoneEvent, FinalEvent
from pydantic import BaseModel, ConfigDict

from ..clients.file import FileResult
from ..clients.stream import FRAME_S, StreamResult
from .stats import percentile


class LatencySummary(BaseModel):
    """Seconds from the moment the audio up to a final's end was sent to the final's arrival.

    `comparable` is false when any clip was streamed off pace 1.0.
    """

    model_config = ConfigDict(frozen=True)

    median_s: float
    p95_s: float
    finals: int
    comparable: bool


def _latencies(result: StreamResult) -> list[float]:
    frames = result.frame_times_s
    if not frames:
        return []
    values = []
    for timed in result.events:
        if isinstance(timed.event, FinalEvent):
            # The frame holding audio second `end`; the epsilon absorbs float division.
            index = math.ceil(timed.event.end / FRAME_S - 1e-9) - 1
            values.append(timed.arrival_s - frames[min(max(index, 0), len(frames) - 1)])
    return values


def final_latency(results: Sequence[StreamResult]) -> LatencySummary | None:
    """Over the clips of one condition; none when they hold no final."""
    values = [v for result in results for v in _latencies(result)]
    if not values:
        return None
    return LatencySummary(
        median_s=percentile(values, 50),
        p95_s=percentile(values, 95),
        finals=len(values),
        comparable=all(r.pace == 1.0 for r in results),
    )


def streaming_tail(result: StreamResult) -> float | None:
    """Seconds from sending `end` to receiving `done`; none if either never happened."""
    if result.end_sent_s is None:
        return None
    for timed in result.events:
        if isinstance(timed.event, DoneEvent):
            return timed.arrival_s - result.end_sent_s
    return None


def real_time_factor(result: FileResult) -> float | None:
    """The request's wall clock over the audio's duration; none for a failed request."""
    if result.response is None or result.response.duration <= 0:
        return None
    return result.elapsed_s / result.response.duration

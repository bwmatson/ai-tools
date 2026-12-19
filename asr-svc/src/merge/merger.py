"""Joins the ASR's timed text and the diarizer's speaker activity into labelled
events."""

from collections.abc import Iterable

from ai_tools_shared.models.asr import FinalEvent, RelabelEvent
from pydantic import BaseModel, ConfigDict

from ..backends.base import ActivityChunk

DEFAULT_FRAME_MS = 10


def join_text(parts: Iterable[str]) -> str:
    """Texts joined by single spaces: a model's pieces may carry their own
    word-boundary spaces."""
    return " ".join(" ".join(parts).split())


class _Final(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    text: str
    start: float
    end: float


class Merger:
    """Holds each final until the diarizer has covered its interval, labels it
    `speaker_N` in order of first appearance (at most `max_speakers`), and
    names a later change of label in a `relabel`."""

    def __init__(self, max_speakers: int) -> None:
        self._max_speakers = max_speakers
        self._frame_ms = DEFAULT_FRAME_MS
        self._rows: list[list[float]] = []
        self._held: list[_Final] = []
        self._sent: dict[int, tuple[_Final, str]] = {}
        self._labels: dict[int, str] = {}  # activity column → label
        self._last_label: str | None = None

    @property
    def speakers(self) -> int:
        """How many speakers have been labelled so far; one once any final is sent."""
        return max(len(self._labels), int(self._last_label is not None))

    def submit(
        self, id: int, text: str, start: float, end: float
    ) -> list[FinalEvent | RelabelEvent]:
        """Queue a final; the events that can be sent now."""
        self._held.append(_Final(id=id, text=text, start=start, end=end))
        return self._release(everything=False)

    def add_activity(self, chunk: ActivityChunk) -> list[FinalEvent | RelabelEvent]:
        """Take more diarizer output; the finals it releases and the relabels it causes."""
        self._frame_ms = chunk.frame_ms
        events: list[FinalEvent | RelabelEvent] = []
        # An append is a revision from the end of the rows held: an earlier
        # revision may have shortened them, leaving sent finals under the new rows.
        from_frame = len(self._rows) if chunk.start_frame is None else chunk.start_frame
        if from_frame > len(self._rows):
            raise ValueError(
                f"revision starts at frame {from_frame}, past the {len(self._rows)} frames held"
            )
        self._rows[from_frame:] = chunk.rows
        for final, label in list(self._sent.values()):
            if self._frame(final.end) <= from_frame:
                continue
            now = self._label(final)
            if now is not None and now != label:
                self._sent[final.id] = (final, now)
                events.append(RelabelEvent(event_id=final.id, speaker=now))
        return events + self._release(everything=False)

    def flush(self) -> list[FinalEvent | RelabelEvent]:
        """The diarizer is done: release every held final."""
        return self._release(everything=True)

    def _release(self, *, everything: bool) -> list[FinalEvent | RelabelEvent]:
        events: list[FinalEvent | RelabelEvent] = []
        while self._held and (everything or self._frame(self._held[0].end) <= len(self._rows)):
            final = self._held.pop(0)
            label = self._label(final) or self._fallback_label()
            self._last_label = label
            self._sent[final.id] = (final, label)
            events.append(
                FinalEvent(
                    id=final.id, text=final.text, start=final.start, end=final.end, speaker=label
                )
            )
        return events

    def _frame(self, seconds: float) -> int:
        return round(seconds * 1000 / self._frame_ms)

    def _fallback_label(self) -> str:
        """For a final with no speaker to name: the last final's label, or
        `speaker_0` for the first. It binds no column, so the first speaker
        heard claims `speaker_0` and nothing is invented."""
        return self._last_label or "speaker_0"

    def _label(self, final: _Final) -> str | None:
        """The label of the speaker with the greatest summed activity over the
        final's interval, a tie going to the earlier-appearing speaker; None
        when no speaker that may be labelled is active there."""
        window = self._rows[self._frame(final.start) : self._frame(final.end)]
        totals = [sum(column) for column in zip(*window, strict=False)]
        full = len(self._labels) >= self._max_speakers
        candidates = [
            c
            for c, total in enumerate(totals)
            if total > 0 and not (full and c not in self._labels)
        ]
        if not candidates:
            return None
        order = list(self._labels)
        column = max(
            candidates,
            key=lambda c: (
                totals[c],
                -(order.index(c) if c in order else len(order)),
                -c,
            ),
        )
        return self._labels.setdefault(column, f"speaker_{len(self._labels)}")

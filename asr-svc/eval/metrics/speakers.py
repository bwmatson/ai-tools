"""Speakers found against the true number."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class SpeakersFound(BaseModel):
    """`table[true][found]` is the number of clips; the error is the mean of |found - true|."""

    model_config = ConfigDict(frozen=True)

    table: dict[int, dict[int, int]]
    mean_absolute_error: float


def speakers_found(pairs: Sequence[tuple[int, int]]) -> SpeakersFound:
    """`pairs` are (true, found) counts, one per clip."""
    table: dict[int, dict[int, int]] = {}
    for true, found in pairs:
        row = table.setdefault(true, {})
        row[found] = row.get(found, 0) + 1
    error = sum(abs(found - true) for true, found in pairs) / len(pairs) if pairs else 0.0
    return SpeakersFound(table=table, mean_absolute_error=error)

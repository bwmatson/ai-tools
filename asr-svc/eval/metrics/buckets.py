"""Named half-open ranges a measure is grouped by: duration, true speaker count, clip length."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class Bucket(BaseModel):
    """`min_value <= x < max_value`; no `max_value` is open-ended."""

    model_config = ConfigDict(frozen=True)

    name: str
    min_value: float
    max_value: float | None = None


def bucket_name(buckets: Sequence[Bucket], value: float) -> str | None:
    """The first bucket holding `value`, if any."""
    for bucket in buckets:
        if bucket.min_value <= value and (bucket.max_value is None or value < bucket.max_value):
            return bucket.name
    return None

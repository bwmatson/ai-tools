import numpy as np
from pydantic import BaseModel, ConfigDict


class RefSegment(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: float
    end: float
    speaker: str


class Clip(BaseModel):
    """A prepared recording: audio at the dataset's own rate, and its reference
    (`text` is None for a set without a transcript, `segments` empty for one without speakers)."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    dataset_id: str
    row_id: str
    audio: np.ndarray
    sample_rate: int
    duration_s: float
    text: str | None
    segments: tuple[RefSegment, ...]
    cropped: bool

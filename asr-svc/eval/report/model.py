"""The report of a run: `report.json` is the dump of `ReportModel`."""

from typing import Literal

from ai_tools_shared.models.asr import ModelInfo
from pydantic import BaseModel, ConfigDict

from ..config import DatasetEntry
from ..datasets.access import NotRun
from ..metrics.compare import Comparison
from ..metrics.der import DerReport
from ..metrics.speakers import SpeakersFound
from ..metrics.stability import Spread, Stability
from ..metrics.timing import LatencySummary
from ..metrics.wer import WerReport


class ConditionResult(BaseModel):
    """One measured condition: its stable id (`callhome-en/der/2spk`) and the two number
    cells as the limits document shows them."""

    model_config = ConfigDict(frozen=True)

    id: str
    streaming: str
    file_route: str


class RouteClipMeasure(BaseModel):
    """One clip on one route; a measure is absent when the clip cannot have it (no transcript,
    no speaker segments) or the route did not complete. Errors are ratios (0.1 is 10%)."""

    model_config = ConfigDict(frozen=True)

    wer: float | None = None
    der: float | None = None
    speakers_found: int | None = None


class ClipResult(BaseModel):
    """`dataset_id` is the set's key (`DatasetEntry.key`)."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str
    row_id: str
    cropped: bool
    duration_s: float = 0.0
    true_speakers: int | None = None
    streaming: RouteClipMeasure | None = None
    file: RouteClipMeasure | None = None
    real_time_factor: float | None = None
    streaming_tail_s: float | None = None


class FailedClip(BaseModel):
    """A measurement that did not complete: the route, and the status or close code if any."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str
    row_id: str
    route: Literal["streaming", "file"]
    code: int | None
    message: str


class SetMeasures(BaseModel):
    """Every measure of one dataset, by route. A measure is absent when the set cannot have it
    (no transcript, no speaker segments) or when every clip of that route did not complete."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str
    wer_streaming: WerReport | None = None
    wer_file: WerReport | None = None
    der_streaming: DerReport | None = None
    der_file: DerReport | None = None
    latency: LatencySummary | None = None
    stability: Stability | None = None
    comparison: Comparison | None = None
    speakers_streaming: SpeakersFound | None = None
    speakers_file: SpeakersFound | None = None
    real_time_factor: Spread | None = None
    streaming_tail_s: Spread | None = None


class ReportModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    profile: str = ""
    pace: float = 1.0
    latency_comparable: bool = True
    service_url: str = ""
    models: list[ModelInfo] = []
    datasets: list[DatasetEntry] = []
    duration_buckets_s: list[float] = []
    collar_each_side_s: float = 0.25
    measures: list[SetMeasures] = []
    conditions: list[ConditionResult] = []
    clips: list[ClipResult] = []
    failed: list[FailedClip] = []
    not_run: list[NotRun] = []
    attributions: list[str] = []

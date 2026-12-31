"""`run`: the plan, then each selected clip through both routes, then the measures."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from ai_tools_shared.models.asr import DoneEvent, FinalEvent, ModelInfo
from pydantic import BaseModel, ConfigDict

from .audio import to_pcm16_16k
from .clients.file import FileResult, transcribe_file
from .clients.stream import Clock, Failure, Sleep, StreamResult, stream_clip
from .config import Config, DatasetEntry, Profile
from .datasets.access import HUB_ERRORS, NotRun
from .datasets.clip import Clip
from .datasets.hub import Hub
from .datasets.selection import select_clips
from .metrics.buckets import Bucket
from .metrics.compare import ClipPair, compare_routes
from .metrics.der import (
    COLLAR,
    DerCell,
    DerClip,
    DerReport,
    Turn,
    clip_der,
    compute_der,
    speakers_in_segments,
    turns_from_segments,
    turns_from_stream,
)
from .metrics.speakers import SpeakersFound, speakers_found
from .metrics.stability import Spread, stability
from .metrics.stats import percentile
from .metrics.timing import final_latency, real_time_factor, streaming_tail
from .metrics.wer import WerClip, WerReport, clip_errors, compute_wer
from .report.model import (
    ClipResult,
    ConditionResult,
    FailedClip,
    ReportModel,
    RouteClipMeasure,
    SetMeasures,
)
from .settings import Settings

MAX_UNCONFIRMED_AUDIO_MIN = 60.0
# A clip with fewer than two speakers is in `der/all` and in no per-count condition.
SPEAKER_BUCKETS = (
    Bucket(name="2spk", min_value=2, max_value=3),
    Bucket(name="3spk", min_value=3, max_value=4),
    Bucket(name="4spk", min_value=4, max_value=5),
    Bucket(name="5+spk", min_value=5),
)
LENGTH_BUCKETS = (
    Bucket(name="under 1 min", min_value=0, max_value=60),
    Bucket(name="1-5 min", min_value=60, max_value=300),
    Bucket(name="over 5 min", min_value=300),
)
Route = Literal["streaming", "file"]


class Plan(BaseModel):
    model_config = ConfigDict(frozen=True)

    clips: int
    audio_minutes: float
    wall_clock_minutes: float
    datasets: tuple[str, ...]

    def render(self) -> str:
        return (
            f"clips: {self.clips}\n"
            f"audio minutes: {self.audio_minutes:.1f}\n"
            f"estimated wall clock: {self.wall_clock_minutes:.1f} minutes "
            "(streaming at the chosen pace; the file route adds less)\n"
            + "".join(f"download: {dataset}\n" for dataset in self.datasets)
        )


def make_plan(entries: Sequence[DatasetEntry], profile: Profile, pace: float) -> Plan:
    """An upper bound from the profile's limits: every set gives its full count of full-length
    clips. Nothing is fetched to make it. `pace` is above zero."""
    clips = len(entries) * profile.clips_per_set
    audio_minutes = clips * profile.max_audio_s / 60
    return Plan(
        clips=clips,
        audio_minutes=audio_minutes,
        wall_clock_minutes=audio_minutes / pace,
        datasets=tuple(entry.key for entry in entries),
    )


def _buckets(edges: Sequence[float]) -> list[Bucket]:
    """Duration buckets from the config's edges: under the first, between pairs, over the last."""
    if not edges:
        return [Bucket(name="all", min_value=0)]
    names = [
        f"under {edges[0]:g} s",
        *(f"{low:g}-{high:g} s" for low, high in zip(edges, edges[1:], strict=False)),
        f"over {edges[-1]:g} s",
    ]
    return [
        Bucket(name=name, min_value=low, max_value=high)
        for name, low, high in zip(names, [0.0, *edges], [*edges, None], strict=True)
    ]


def _pcm(clip: Clip) -> bytes:
    return to_pcm16_16k(clip.audio, clip.sample_rate)


def _text(stream: StreamResult) -> str:
    return " ".join(t.event.text for t in stream.events if isinstance(t.event, FinalEvent))


def _pct(value: float | None) -> str:
    return "" if value is None else f"{value * 100:.1f}%"


class _Measured(BaseModel):
    """One clip with what both routes made of it."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    clip: Clip
    stream: StreamResult
    file: FileResult

    @property
    def streamed(self) -> bool:
        return self.stream.failure is None

    @property
    def reference(self) -> list[Turn]:
        return [Turn(start=s.start, end=s.end, speaker=s.speaker) for s in self.clip.segments]

    @property
    def true_speakers(self) -> int | None:
        return len({s.speaker for s in self.clip.segments}) or None

    @property
    def streaming_speakers(self) -> int | None:
        done = [t.event for t in self.stream.events if isinstance(t.event, DoneEvent)]
        return done[0].speakers if self.streamed and done else None

    @property
    def file_speakers(self) -> int | None:
        response = self.file.response
        return speakers_in_segments(response) if response else None

    def hypothesis_text(self, route: Route) -> str | None:
        """What the route transcribed; none if the route did not complete."""
        if route == "streaming":
            return _text(self.stream) if self.streamed else None
        return self.file.response.text if self.file.response else None

    def hypothesis_turns(self, route: Route, *, apply_relabels: bool = True) -> list[Turn] | None:
        if route == "streaming":
            if not self.streamed:
                return None
            return turns_from_stream(self.stream, apply_relabels=apply_relabels)
        return turns_from_segments(self.file.response) if self.file.response else None


def _wer(measured: Sequence[_Measured], route: Route, edges: Sequence[float]) -> WerReport | None:
    clips = [
        WerClip(reference=m.clip.text, hypothesis=text, duration_s=m.clip.duration_s)
        for m in measured
        if m.clip.text is not None and (text := m.hypothesis_text(route)) is not None
    ]
    report = compute_wer(clips, _buckets(edges)) if clips else None
    return report if report and report.overall else None


def _der(measured: Sequence[_Measured], route: Route) -> DerReport | None:
    clips = [
        DerClip(
            reference=m.reference,
            hypothesis=turns,
            first_emitted=(
                m.hypothesis_turns(route, apply_relabels=False) if route == "streaming" else None
            ),
            duration_s=m.clip.duration_s,
            n_speakers=m.true_speakers or 0,
        )
        for m in measured
        if m.clip.segments and (turns := m.hypothesis_turns(route)) is not None
    ]
    return compute_der(clips, SPEAKER_BUCKETS, LENGTH_BUCKETS) if clips else None


def _route_measure(m: _Measured, route: Route) -> RouteClipMeasure | None:
    text, turns = m.hypothesis_text(route), m.hypothesis_turns(route)
    if text is None or turns is None:
        return None
    wer = None
    if m.clip.text is not None:
        errors, words = clip_errors(m.clip.text, text)
        wer = errors / words if words else None
    der = clip_der(m.reference, turns, m.clip.duration_s) if m.clip.segments else None
    found = m.streaming_speakers if route == "streaming" else m.file_speakers
    return RouteClipMeasure(wer=wer, der=der, speakers_found=found)


def _clip_result(key: str, m: _Measured) -> ClipResult:
    return ClipResult(
        dataset_id=key,
        row_id=m.clip.row_id,
        cropped=m.clip.cropped,
        duration_s=m.clip.duration_s,
        true_speakers=m.true_speakers,
        streaming=_route_measure(m, "streaming"),
        file=_route_measure(m, "file"),
        real_time_factor=real_time_factor(m.file),
        streaming_tail_s=streaming_tail(m.stream) if m.streamed else None,
    )


def _spread(values: Sequence[float | None]) -> Spread | None:
    present = [v for v in values if v is not None]
    if not present:
        return None
    return Spread(median=percentile(present, 50), p95=percentile(present, 95), maximum=max(present))


def _pair(m: _Measured) -> ClipPair:
    """Both routes' results for a clip that completed on both."""
    segments = bool(m.clip.segments)
    return ClipPair(
        reference_text=m.clip.text or "",
        streaming_text=m.hypothesis_text("streaming") or "",
        file_text=m.hypothesis_text("file") or "",
        reference_turns=m.reference if segments else None,
        streaming_turns=m.hypothesis_turns("streaming") if segments else None,
        file_turns=m.hypothesis_turns("file") if segments else None,
        duration_s=m.clip.duration_s if segments else None,
        true_speakers=m.true_speakers,
        streaming_speakers=m.streaming_speakers,
        file_speakers=m.file_speakers,
    )


def _found(measured: Sequence[_Measured], route: Route) -> SpeakersFound | None:
    pairs = []
    for m in measured:
        found = m.streaming_speakers if route == "streaming" else m.file_speakers
        if m.true_speakers is not None and found is not None:
            pairs.append((m.true_speakers, found))
    return speakers_found(pairs) if pairs else None


def _measures(key: str, measured: Sequence[_Measured], edges: Sequence[float]) -> SetMeasures:
    streams = [m.stream for m in measured if m.streamed]
    both = [m for m in measured if m.streamed and m.file.response is not None]
    return SetMeasures(
        dataset_id=key,
        wer_streaming=_wer(measured, "streaming", edges),
        wer_file=_wer(measured, "file", edges),
        der_streaming=_der(measured, "streaming"),
        der_file=_der(measured, "file"),
        latency=final_latency(streams),
        stability=stability(streams) if streams else None,
        comparison=compare_routes([_pair(m) for m in both]) if both else None,
        speakers_streaming=_found(measured, "streaming"),
        speakers_file=_found(measured, "file"),
        real_time_factor=_spread([real_time_factor(m.file) for m in measured]),
        streaming_tail_s=_spread([streaming_tail(m.stream) for m in measured if m.streamed]),
    )


def _wer_cell(report: WerReport | None) -> str:
    return _pct(report.overall.wer) if report and report.overall else ""


def _der_cell(cell: DerCell | None) -> str:
    return _pct(cell.der) if cell else ""


def _der_conditions(
    key: str, streaming: DerReport | None, file_route: DerReport | None
) -> list[ConditionResult]:
    """DER over every clip, then by each speaker count either route has."""
    cells = [
        (
            "all",
            streaming.overall if streaming else None,
            file_route.overall if file_route else None,
        ),
        *(
            (
                bucket.name,
                streaming.by_speaker_count.get(bucket.name) if streaming else None,
                file_route.by_speaker_count.get(bucket.name) if file_route else None,
            )
            for bucket in SPEAKER_BUCKETS
        ),
    ]
    return [
        ConditionResult(id=f"{key}/der/{name}", streaming=_der_cell(s), file_route=_der_cell(f))
        for name, s, f in cells
        if s or f
    ]


def _conditions(key: str, measures: SetMeasures) -> list[ConditionResult]:
    out = []
    wer_s, wer_f = measures.wer_streaming, measures.wer_file
    if wer_s or wer_f:
        out.append(
            ConditionResult(
                id=f"{key}/wer/all", streaming=_wer_cell(wer_s), file_route=_wer_cell(wer_f)
            )
        )
    return out + _der_conditions(key, measures.der_streaming, measures.der_file)


def _failures(key: str, m: _Measured) -> list[FailedClip]:
    routes: list[tuple[Route, Failure | None]] = [
        ("streaming", m.stream.failure),
        ("file", m.file.failure),
    ]
    return [
        FailedClip(
            dataset_id=key,
            row_id=m.clip.row_id,
            route=route,
            code=failure.code,
            message=failure.message,
        )
        for route, failure in routes
        if failure
    ]


def run_measurements(
    config: Config,
    entries: Sequence[DatasetEntry],
    profile_name: str,
    hub: Hub,
    settings: Settings,
    models: list[ModelInfo],
    not_run: Sequence[NotRun],
    pace: float,
    *,
    clock: Clock | None = None,
    sleep: Sleep | None = None,
) -> ReportModel:
    """Select each set's clips, send each through the stream and the file route, measure.

    `clock` and `sleep` default to the real ones. A set the hub stops answering for is listed
    as not run, and what was measured for the others stays."""
    profile = config.profiles[profile_name]
    api_key = settings.api_key or ""
    stream_options: dict[str, Any] = {"clock": clock}
    if sleep is not None:
        stream_options["sleep"] = sleep
    clips_out: list[ClipResult] = []
    failed: list[FailedClip] = []
    conditions: list[ConditionResult] = []
    all_measures: list[SetMeasures] = []
    ran: list[DatasetEntry] = []
    skipped = list(not_run)
    for entry in entries:
        try:
            selected = select_clips(config, entry, profile, hub, settings.hf_token)
        except (*HUB_ERRORS, OSError, RuntimeError, ValueError) as error:
            skipped.append(
                NotRun(
                    dataset_id=entry.id,
                    cause="unreachable",
                    reason=(
                        f"dataset {entry.key} stopped answering during the run "
                        f"({type(error).__name__}); it has no measurements"
                    ),
                )
            )
            continue
        ran.append(entry)
        measured = []
        for clip in selected:
            pcm = _pcm(clip)
            stream = asyncio.run(
                stream_clip(settings.url, api_key, pcm, pace=pace, **stream_options)
            )
            file = transcribe_file(settings.url, api_key, pcm, clock=clock)
            m = _Measured(clip=clip, stream=stream, file=file)
            measured.append(m)
            clips_out.append(_clip_result(entry.key, m))
            failed += _failures(entry.key, m)
        measures = _measures(entry.key, measured, config.duration_buckets_s)
        all_measures.append(measures)
        conditions += _conditions(entry.key, measures)
    return ReportModel(
        run_id=datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f"),
        profile=profile_name,
        pace=pace,
        latency_comparable=pace == 1.0,
        service_url=settings.url,
        models=models,
        datasets=ran,
        duration_buckets_s=list(config.duration_buckets_s),
        collar_each_side_s=COLLAR / 2,
        measures=all_measures,
        conditions=conditions,
        clips=clips_out,
        failed=failed,
        not_run=skipped,
        attributions=[f"{e.key} (revision {e.revision}), licence: {e.licence}" for e in ran],
    )

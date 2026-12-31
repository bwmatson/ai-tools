"""The whole of `summary.md` and the condition cells for one report with every measure."""

from pathlib import Path

from ai_tools_shared.models.asr import ModelInfo
from eval.datasets.access import NotRun
from eval.metrics.compare import Comparison
from eval.metrics.der import DerCell, DerReport
from eval.metrics.speakers import SpeakersFound
from eval.metrics.stability import Spread, Stability
from eval.metrics.timing import LatencySummary
from eval.metrics.wer import WerCell, WerReport
from eval.report.model import (
    ClipResult,
    ConditionResult,
    FailedClip,
    ReportModel,
    RouteClipMeasure,
    SetMeasures,
)
from eval.report.summary import render_summary
from eval.run import _conditions

GOLDEN = Path(__file__).with_name("summary_golden.txt")


def wer(value: float, *buckets: str) -> WerReport:
    cell = WerCell(wer=value, errors=1, words=10, clips=1)
    return WerReport(
        normalizer_name="n",
        normalizer_version="1",
        overall=cell,
        by_bucket={name: cell for name in buckets},
    )


def der(value: float, *speakers: str, first: bool = False) -> DerReport:
    cell = DerCell(der=value, missed=0.01, false_alarm=0.02, confusion=0.03, reference_s=9, clips=2)
    return DerReport(
        collar_each_side_s=0.25,
        overlap_scored=True,
        overall=cell,
        first_emitted=cell if first else None,
        by_speaker_count={name: cell for name in speakers},
        by_length={"under 1 min": cell},
    )


SPREAD = Spread(median=1, p95=2, maximum=3)
FULL = SetMeasures(
    dataset_id="full",
    wer_streaming=wer(0.1, "under 10 s", "over 10 s"),
    wer_file=wer(0.2, "over 10 s", "10-20 s"),
    der_streaming=der(0.3, "2spk", "4spk", first=True),
    der_file=der(0.4, "3spk", "4spk"),
    latency=LatencySummary(median_s=0.5, p95_s=0.9, finals=4, comparable=True),
    stability=Stability(relabels_per_clip=[1, 2], share_relabelled=0.25, lateness_s=SPREAD),
    comparison=Comparison(
        clips=2, mean_wer_difference=-0.1, streaming_worse=1, mean_speakers_error_difference=0.5
    ),
    speakers_streaming=SpeakersFound(table={3: {2: 1, 1: 1}, 2: {2: 2}}, mean_absolute_error=0.5),
    speakers_file=SpeakersFound(table={2: {1: 1}}, mean_absolute_error=1),
    real_time_factor=SPREAD,
    streaming_tail_s=SPREAD,
)
FILE_ONLY = SetMeasures(
    dataset_id="file-only",
    wer_file=wer(0.2),
    der_file=der(0.4, "2spk"),
    stability=Stability(relabels_per_clip=[0], share_relabelled=0, lateness_s=None),
)
EMPTY = SetMeasures(dataset_id="empty")


def report() -> ReportModel:
    measures = [FULL, FILE_ONLY, EMPTY]
    return ReportModel(
        run_id="r1",
        profile="quick",
        pace=2,
        latency_comparable=False,
        service_url="http://asr",
        models=[ModelInfo(id="m", revision="a" * 40)],
        measures=measures,
        conditions=[c for m in measures for c in _conditions(m.dataset_id, m)]
        + [ConditionResult(id="blank", streaming="", file_route="")],
        clips=[
            ClipResult(
                dataset_id="full",
                row_id="a",
                cropped=True,
                true_speakers=2,
                streaming=RouteClipMeasure(wer=0.1, speakers_found=2),
                file=RouteClipMeasure(der=0.2),
                real_time_factor=0.5,
                streaming_tail_s=1.5,
            ),
            ClipResult(dataset_id="full", row_id="b", cropped=False),
        ],
        failed=[FailedClip(dataset_id="full", row_id="b", route="file", code=500, message="x")],
        not_run=[NotRun(dataset_id="gone", cause="unreachable", reason="it went away")],
        attributions=["full (revision x), licence: y"],
    )


def test_the_summary_is_written_as_before() -> None:
    assert render_summary(report()) == GOLDEN.read_text()


def test_a_bare_report_says_nothing_was_left_out() -> None:
    assert render_summary(ReportModel(run_id="r0", profile="p")) == (
        "# ASR evaluation r0\n\n- Profile: p\n- Service: \n- Streaming pace: 1\n\n"
        "## Models\n\n| Model | Revision |\n| --- | --- |\n\n"
        "## Conditions\n\n| Condition | Streaming | File route |\n| --- | --- | --- |\n\n"
        "## Cropped\n\nNothing was cropped.\n\n## Not run\n\nEvery dataset ran.\n\n"
        "## Measurements that did not complete\n\nEvery measurement completed.\n\n"
        "## Attributions\n\n"
    )


def test_conditions_name_every_speaker_count_either_route_has() -> None:
    assert [(c.id, c.streaming, c.file_route) for c in _conditions("s", FULL)] == [
        ("s/wer/all", "10.0%", "20.0%"),
        ("s/der/all", "30.0%", "40.0%"),
        ("s/der/2spk", "30.0%", ""),
        ("s/der/3spk", "", "40.0%"),
        ("s/der/4spk", "30.0%", "40.0%"),
    ]
    assert [(c.id, c.streaming, c.file_route) for c in _conditions("f", FILE_ONLY)] == [
        ("f/wer/all", "", "20.0%"),
        ("f/der/all", "", "40.0%"),
        ("f/der/2spk", "", "40.0%"),
    ]
    assert _conditions("e", EMPTY) == []

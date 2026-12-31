"""The key lines of each `summary.md` section and the condition cells, for one report with
every measure."""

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


def sections(summary: str) -> dict[str, list[str]]:
    """The non-blank lines under each `##` heading; the preamble is under ""."""
    found: dict[str, list[str]] = {"": []}
    name = ""
    for line in summary.splitlines():
        if line.startswith("## "):
            name = line.removeprefix("## ")
            found[name] = []
        elif line:
            found[name].append(line)
    return found


def rows(lines: list[str]) -> list[str]:
    """A table's rows, without its heading and rule."""
    return [line for line in lines if line.startswith("|")][2:]


def test_the_summary_has_its_sections_in_order() -> None:
    assert list(sections(render_summary(report()))) == [
        "",
        "Models",
        "Conditions",
        "Word error rate by duration bucket",
        "Diarization error rate",
        "Speakers found against true",
        "Streaming against the file route",
        "Timing and label stability",
        "Clips",
        "Cropped",
        "Not run",
        "Measurements that did not complete",
        "Attributions",
    ]


def test_each_table_names_its_columns() -> None:
    found = sections(render_summary(report()))

    headings = {
        name: next(line for line in lines if line.startswith("|")).strip("| ").split(" | ")
        for name, lines in found.items()
        if any(line.startswith("|") for line in lines)
    }
    assert headings["Conditions"] == ["Condition", "Streaming", "File route"]
    assert headings["Word error rate by duration bucket"][:2] == ["Set", "Bucket"]
    assert headings["Diarization error rate"][-4:] == [
        "Missed",
        "False alarm",
        "Confusion",
        "Clips",
    ]
    assert headings["Speakers found against true"][-1] == "Mean absolute error"
    assert headings["Streaming against the file route"][2] == "Mean WER difference"
    assert headings["Clips"][-2:] == ["Real-time factor", "Streaming tail"]


def test_the_run_and_its_conditions() -> None:
    found = sections(render_summary(report()))

    assert found[""] == [
        "# ASR evaluation r1",
        "- Profile: quick",
        "- Service: http://asr",
        "- Streaming pace: 2",
        "Latency is not comparable: the stream ran at pace 2, not real time.",
    ]
    assert rows(found["Models"]) == [f"| m | {'a' * 40} |"]
    conditions = rows(found["Conditions"])
    assert len(conditions) == 9
    assert conditions[0] == "| full/wer/all | 10.0% | 20.0% |"
    assert conditions[2] == "| full/der/2spk | 30.0% | - |"
    assert conditions[-1] == "| blank | - | - |"


def test_the_error_rates() -> None:
    found = sections(render_summary(report()))

    words = rows(found["Word error rate by duration bucket"])
    assert len(words) == 5
    assert words[1] == "| full | under 10 s | 10.0% (1/10 words) | - |"
    assert words[3] == "| full | 10-20 s | - | 20.0% (1/10 words) |"
    speakers = found["Diarization error rate"]
    assert "the collar is 0.25 s each side, overlapped speech is scored" in speakers[0]
    scores = rows(speakers)
    assert len(scores) == 12
    cell = "1.0% | 2.0% | 3.0% | 2 |"
    assert scores[1] == f"| full | streaming | labels as first emitted | 30.0% | {cell}"
    assert scores[2] == f"| full | streaming | speakers 2spk | 30.0% | {cell}"
    assert scores[8] == f"| full | file | length under 1 min | 40.0% | {cell}"
    assert rows(found["Speakers found against true"]) == [
        "| full | streaming | true 2: found 2 in 2; true 3: found 1 in 1, found 2 in 1 | 0.50 |",
        "| full | file | true 2: found 1 in 1 | 1.00 |",
    ]
    assert rows(found["Streaming against the file route"]) == [
        "| full | 2 | -10.0% | 1 | - | 0 | 0.50 | 0 |"
    ]


def test_the_timings_and_clips() -> None:
    found = sections(render_summary(report()))

    assert found["Timing and label stability"] == [
        "- full: final latency median 0.50 s, 95th percentile 0.90 s over 4 finals",
        "- full: 3 relabels, 25.0% of finals relabelled at least once, "
        "lateness median 1.00 s, 95th percentile 2.00 s, maximum 3.00 s",
        "- full: file route real-time factor median 1.00, 95th percentile 2.00, maximum 3.00",
        "- full: streaming tail, from `end` to `done`: median 1.00 s, 95th percentile 2.00 s, "
        "maximum 3.00 s",
        "- file-only: 0 relabels, 0.0% of finals relabelled at least once",
    ]
    assert rows(found["Clips"]) == [
        "| full | a | cropped | 10.0% | - | - | 20.0% | 2 / 2 / - | 0.50 | 1.50 s |",
        "| full | b | - | - | - | - | - | - / - / - | - | - |",
    ]


def test_what_was_left_out_is_named() -> None:
    found = sections(render_summary(report()))

    assert found["Cropped"] == ["- full a: cropped"]
    assert found["Not run"] == ["- gone: it went away"]
    assert found["Measurements that did not complete"] == ["- full b, file route, code 500"]
    assert found["Attributions"] == ["- full (revision x), licence: y"]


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

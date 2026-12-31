"""`summary.md`: tables and statements of what was measured, with no verdict."""

from collections.abc import Callable

from ..metrics.der import DerCell
from ..metrics.speakers import SpeakersFound
from ..metrics.stability import Spread
from ..metrics.wer import WerReport
from .model import ClipResult, ReportModel, RouteClipMeasure, SetMeasures
from .tables import markdown_row


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    return [
        markdown_row(header),
        markdown_row(["---"] * len(header)),
        *(markdown_row(row) for row in rows),
        "",
    ]


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def _num(value: float | None, unit: str = "") -> str:
    return "-" if value is None else f"{value:.2f}{unit}"


def _spread(spread: Spread | None, unit: str) -> str:
    if spread is None:
        return "-"
    return (
        f"median {spread.median:.2f}{unit}, 95th percentile {spread.p95:.2f}{unit}, "
        f"maximum {spread.maximum:.2f}{unit}"
    )


def _wer_rows(measures: SetMeasures) -> list[list[str]]:
    streaming, file = measures.wer_streaming, measures.wer_file
    reports: list[WerReport] = [r for r in (streaming, file) if r]
    names = list(dict.fromkeys(name for r in reports for name in r.by_bucket))
    rows = []
    for label, pick in [("all", lambda r: r.overall)] + [
        (name, lambda r, n=name: r.by_bucket.get(n)) for name in names
    ]:
        cells = [pick(streaming) if streaming else None, pick(file) if file else None]
        rows.append(
            [
                measures.dataset_id,
                label,
                *(f"{_pct(c.wer)} ({c.errors}/{c.words} words)" if c else "-" for c in cells),
            ]
        )
    return rows


def _der_rows(measures: SetMeasures) -> list[list[str]]:
    rows = []
    for route, report in (("streaming", measures.der_streaming), ("file", measures.der_file)):
        if report is None:
            continue
        groups: list[tuple[str, DerCell | None]] = [
            ("all", report.overall),
            ("labels as first emitted", report.first_emitted),
            *((f"speakers {k}", v) for k, v in report.by_speaker_count.items()),
            *((f"length {k}", v) for k, v in report.by_length.items()),
        ]
        rows += [
            [
                measures.dataset_id,
                route,
                label,
                _pct(cell.der),
                _pct(cell.missed),
                _pct(cell.false_alarm),
                _pct(cell.confusion),
                str(cell.clips),
            ]
            for label, cell in groups
            if cell is not None
        ]
    return rows


def _speakers_rows(measures: SetMeasures) -> list[list[str]]:
    rows = []
    for route, found in (
        ("streaming", measures.speakers_streaming),
        ("file", measures.speakers_file),
    ):
        if found is None:
            continue
        rows.append([measures.dataset_id, route, _found(found), f"{found.mean_absolute_error:.2f}"])
    return rows


def _found(found: SpeakersFound) -> str:
    return "; ".join(
        f"true {true}: " + ", ".join(f"found {n} in {count}" for n, count in sorted(row.items()))
        for true, row in sorted(found.table.items())
    )


def _timing(measures: SetMeasures) -> list[str]:
    lines = []
    name = measures.dataset_id
    if measures.latency:
        latency = measures.latency
        lines.append(
            f"- {name}: final latency median {latency.median_s:.2f} s, "
            f"95th percentile {latency.p95_s:.2f} s over {latency.finals} finals"
        )
    if measures.stability:
        stability = measures.stability
        lines.append(
            f"- {name}: {sum(stability.relabels_per_clip)} relabels, "
            f"{stability.share_relabelled:.1%} of finals relabelled at least once"
            + (f", lateness {_spread(stability.lateness_s, ' s')}" if stability.lateness_s else "")
        )
    if measures.real_time_factor:
        lines.append(
            f"- {name}: file route real-time factor {_spread(measures.real_time_factor, '')}"
        )
    if measures.streaming_tail_s:
        lines.append(
            f"- {name}: streaming tail, from `end` to `done`: "
            f"{_spread(measures.streaming_tail_s, ' s')}"
        )
    return lines


def _comparison_rows(measures: SetMeasures) -> list[list[str]]:
    c = measures.comparison
    if c is None:
        return []
    return [
        [
            measures.dataset_id,
            str(c.clips),
            _pct(c.mean_wer_difference),
            str(c.streaming_worse),
            _pct(c.mean_der_difference),
            str(c.der_streaming_worse),
            _num(c.mean_speakers_error_difference),
            str(c.speakers_streaming_worse),
        ]
    ]


def _clip_row(clip: ClipResult) -> list[str]:
    def route(measure: RouteClipMeasure | None, pick: Callable[[RouteClipMeasure], float | None]):
        return _pct(pick(measure)) if measure else "-"

    def found(measure: RouteClipMeasure | None) -> str:
        return (
            str(measure.speakers_found) if measure and measure.speakers_found is not None else "-"
        )

    return [
        clip.dataset_id,
        clip.row_id,
        "cropped" if clip.cropped else "-",
        route(clip.streaming, lambda m: m.wer),
        route(clip.file, lambda m: m.wer),
        route(clip.streaming, lambda m: m.der),
        route(clip.file, lambda m: m.der),
        f"{clip.true_speakers if clip.true_speakers is not None else '-'}"
        f" / {found(clip.streaming)} / {found(clip.file)}",
        _num(clip.real_time_factor),
        _num(clip.streaming_tail_s, " s"),
    ]


def _der_note(report: ReportModel) -> str:
    return (
        "DER is scored on the intervals of the transcribed text, not on voice activity, so it "
        "includes the effect of gaps and word boundaries; the collar is "
        f"{report.collar_each_side_s:g} s each side, overlapped speech is scored, and the "
        "figures are not comparable with published DERs."
    )


def _section(
    title: str, header: list[str], rows: list[list[str]], note: str | None = None
) -> list[str]:
    """A titled table, or nothing at all when it has no rows."""
    if not rows:
        return []
    intro = [] if note is None else [note, ""]
    return [f"## {title}", "", *intro, *_table(header, rows)]


def _listed(title: str, lines: list[str], none: str) -> list[str]:
    return [f"## {title}", "", *(lines or [none]), ""]


def _preamble(report: ReportModel) -> list[str]:
    out = [f"# ASR evaluation {report.run_id}", ""]
    out += [
        f"- Profile: {report.profile}",
        f"- Service: {report.service_url}",
        f"- Streaming pace: {report.pace:g}",
        "",
    ]
    if not report.latency_comparable:
        out += [
            f"Latency is not comparable: the stream ran at pace {report.pace:g}, not real time.",
            "",
        ]
    out += ["## Models", ""]
    out += _table(["Model", "Revision"], [[m.id, m.revision] for m in report.models])
    out += ["## Conditions", ""]
    out += _table(
        ["Condition", "Streaming", "File route"],
        [[c.id, c.streaming or "-", c.file_route or "-"] for c in report.conditions],
    )
    return out


def _measure_sections(report: ReportModel) -> list[str]:
    wer_rows = [
        row for m in report.measures for row in _wer_rows(m) if m.wer_streaming or m.wer_file
    ]
    out = _section(
        "Word error rate by duration bucket",
        ["Set", "Bucket", "Streaming", "File route"],
        wer_rows,
    )
    out += _section(
        "Diarization error rate",
        ["Set", "Route", "Group", "DER", "Missed", "False alarm", "Confusion", "Clips"],
        [row for m in report.measures for row in _der_rows(m)],
        _der_note(report),
    )
    out += _section(
        "Speakers found against true",
        ["Set", "Route", "Clips by true and found", "Mean absolute error"],
        [row for m in report.measures for row in _speakers_rows(m)],
    )
    out += _section(
        "Streaming against the file route",
        [
            "Set",
            "Clips",
            "Mean WER difference",
            "Streaming worse (WER)",
            "Mean DER difference",
            "Streaming worse (DER)",
            "Mean speakers error difference",
            "Streaming worse (speakers)",
        ],
        [row for m in report.measures for row in _comparison_rows(m)],
        "Differences are streaming minus file route, over the clips both routes completed.",
    )
    timing = [line for m in report.measures for line in _timing(m)]
    if timing:
        out += ["## Timing and label stability", "", *timing, ""]
    return out


def _clips_section(report: ReportModel) -> list[str]:
    return _section(
        "Clips",
        [
            "Set",
            "Clip",
            "Cropped",
            "WER streaming",
            "WER file",
            "DER streaming",
            "DER file",
            "Speakers true / streaming / file",
            "Real-time factor",
            "Streaming tail",
        ],
        [_clip_row(c) for c in report.clips],
    )


def render_summary(report: ReportModel) -> str:
    out = _preamble(report) + _measure_sections(report) + _clips_section(report)
    out += _listed(
        "Cropped",
        [f"- {c.dataset_id} {c.row_id}: cropped" for c in report.clips if c.cropped],
        "Nothing was cropped.",
    )
    out += _listed(
        "Not run",
        [f"- {n.dataset_id}: {n.reason}" for n in report.not_run],
        "Every dataset ran.",
    )
    out += _listed(
        "Measurements that did not complete",
        [f"- {f.dataset_id} {f.row_id}, {f.route} route, code {f.code}" for f in report.failed],
        "Every measurement completed.",
    )
    out += ["## Attributions", ""]
    out += [f"- {line}" for line in report.attributions]
    return "\n".join(out) + "\n"

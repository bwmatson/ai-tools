"""The known-limits document: a run's numbers merged in, a person's decisions left alone."""

import re

from .model import ReportModel
from .tables import markdown_row

COLUMNS = ["Condition", "Streaming", "File route", "Run", "Status", "Notes"]
UNDECIDED = "undecided"
_NUMBERS = slice(1, 4)


_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def _raw_cells(line: str) -> list[str]:
    """The pieces of a row between its unescaped pipes, unstripped: the first and last are the
    empty ends outside the outer pipes, and cell `i` is piece `i + 1`."""
    return _UNESCAPED_PIPE.split(line)


def _cells(line: str) -> list[str]:
    return [piece.strip() for piece in _raw_cells(line)[1:-1]]


def _header_at(lines: list[str]) -> int:
    """The line the table's header is on; an empty table is added when there is none."""
    header = next(
        (i for i, line in enumerate(lines) if line.startswith("|") and _cells(line) == COLUMNS),
        None,
    )
    if header is not None:
        return header
    if lines and lines[-1].strip():
        lines.append("")
    header = len(lines)
    lines += [markdown_row(COLUMNS), markdown_row(["---"] * len(COLUMNS))]
    return header


def merge_limits(document: str, report: ReportModel) -> str:
    """`document` with the report's conditions in the table: the Streaming, File route and Run
    cells of a known condition refreshed, a new condition added as `undecided`. Status and Notes
    are never written for a known row; a row the report does not mention is left as it was."""
    lines = document.splitlines()
    first = _header_at(lines) + 2
    end = first
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    known = {_cells(line)[0]: i for i, line in enumerate(lines[first:end], first)}
    added = []
    for condition in report.conditions:
        numbers = [condition.streaming, condition.file_route, report.run_id]
        if condition.id in known:
            # Only the number cells are replaced; every other character of the row stays.
            pieces = _raw_cells(lines[known[condition.id]])
            pieces[1 + _NUMBERS.start : 1 + _NUMBERS.stop] = [f" {n} " for n in numbers]
            lines[known[condition.id]] = "|".join(pieces)
        else:
            added.append(markdown_row([condition.id, *numbers, UNDECIDED, ""]))
    lines[end:end] = added
    return "\n".join(lines) + "\n"

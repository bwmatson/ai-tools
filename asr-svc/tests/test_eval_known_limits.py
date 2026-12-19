"""The committed `docs/asr-known-limits.md` is a template: no number and no decision yet."""

from pathlib import Path

DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "asr-known-limits.md"
COLUMNS = ["Condition", "Streaming", "File route", "Run", "Status", "Notes"]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table() -> list[dict[str, str]]:
    lines = [line for line in DOCUMENT.read_text().splitlines() if line.startswith("|")]
    assert _cells(lines[0]) == COLUMNS
    return [dict(zip(COLUMNS, cells, strict=True)) for cells in map(_cells, lines[2:])]


def test_the_table_has_the_columns_the_spec_names_and_a_row_per_condition():
    rows = _table()

    assert rows
    ids = [row["Condition"] for row in rows]
    assert all(ids)
    assert len(set(ids)) == len(ids)


def test_every_row_is_undecided_with_empty_number_cells():
    for row in _table():
        assert row["Status"] == "undecided", row
        assert (row["Streaming"], row["File route"], row["Run"]) == ("", "", ""), row

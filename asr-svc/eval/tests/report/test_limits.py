"""`limits` fills the known-limits document from a report and never decides a status."""

import pytest
from eval.cli import main
from fakes.run_world import make_report, write_report

COLUMNS = ["Condition", "Streaming", "File route", "Run", "Status", "Notes"]
PROSE = "How to read this: a number is a measurement, a status is a person's decision."
DOCUMENT = f"""# Known limits

{PROSE}

| Condition | Streaming | File route | Run | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| callhome/der/2spk | 31.0% | 22.0% | old-run | {{status}} | phone audio, one speaker pair |
| ami/der/4spk | 50.0% | 40.0% | old-run | undecided |  |
"""


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _rows(text: str) -> dict[str, dict[str, str]]:
    """The document's table rows by condition id."""
    lines = [line for line in text.splitlines() if line.startswith("|")]
    assert _cells(lines[0]) == COLUMNS
    return {cells[0]: dict(zip(COLUMNS, cells, strict=True)) for cells in map(_cells, lines[2:])}


def _limits(tmp_path, report, *flags, document_text=None):
    run_dir = write_report(tmp_path / "results" / report.run_id, report)
    document = tmp_path / "asr-known-limits.md"
    if document_text is not None:
        document.write_text(document_text)
    code = main(["limits", "--run", str(run_dir), "--document", str(document), *flags])
    return code, document


def test_write_on_an_empty_document_gives_one_undecided_row_per_condition(tmp_path):
    report = make_report(
        "run-1",
        {
            "callhome/der/2spk": ("31.0%", "22.0%"),
            "ami/wer/all": ("12.5%", "9.0%"),
            "librispeech/wer/under-10s": ("4.0%", "3.5%"),
        },
    )

    code, document = _limits(tmp_path, report, "--write", document_text="")

    rows = _rows(document.read_text())
    assert code == 0
    assert set(rows) == {c.id for c in report.conditions}
    for condition in report.conditions:
        row = rows[condition.id]
        assert row["Streaming"] == condition.streaming
        assert row["File route"] == condition.file_route
        assert row["Run"] == "run-1"
        assert row["Status"] == "undecided"


@pytest.mark.parametrize("status", ["accept", "fix", "needs a different model"])
def test_write_keeps_a_persons_decision_and_refreshes_only_the_numbers(tmp_path, status):
    report = make_report(
        "run-2",
        {"callhome/der/2spk": ("28.0%", "21.0%"), "voxconverse/der/3spk": ("44.0%", "39.0%")},
    )

    code, document = _limits(
        tmp_path, report, "--write", document_text=DOCUMENT.format(status=status)
    )

    text = document.read_text()
    rows = _rows(text)
    assert code == 0
    assert PROSE in text
    assert rows["callhome/der/2spk"] == {
        "Condition": "callhome/der/2spk",
        "Streaming": "28.0%",
        "File route": "21.0%",
        "Run": "run-2",
        "Status": status,
        "Notes": "phone audio, one speaker pair",
    }
    assert rows["voxconverse/der/3spk"]["Status"] == "undecided"
    assert rows["voxconverse/der/3spk"]["Notes"] == ""
    assert rows["voxconverse/der/3spk"]["Streaming"] == "44.0%"
    # A condition this run did not measure is left exactly as it was.
    assert rows["ami/der/4spk"]["Streaming"] == "50.0%"
    assert rows["ami/der/4spk"]["Run"] == "old-run"


def test_without_write_the_document_is_printed_and_no_file_changes(tmp_path, capsys):
    report = make_report("run-3", {"callhome/der/2spk": ("28.0%", "21.0%")})
    original = DOCUMENT.format(status="accept")

    code, document = _limits(tmp_path, report, document_text=original)

    printed = capsys.readouterr().out
    assert code == 0
    assert document.read_text() == original
    assert _rows(printed)["callhome/der/2spk"]["Streaming"] == "28.0%"
    assert _rows(printed)["callhome/der/2spk"]["Status"] == "accept"


def test_without_write_a_missing_document_is_printed_and_not_created(tmp_path, capsys):
    report = make_report("run-4", {"callhome/der/2spk": ("28.0%", "21.0%")})

    code, document = _limits(tmp_path, report)

    assert code == 0
    assert not document.exists()
    assert _rows(capsys.readouterr().out)["callhome/der/2spk"]["Status"] == "undecided"


def test_write_keeps_a_note_with_an_escaped_pipe_byte_for_byte(tmp_path):
    note = r"headset \| far-field differ"
    row = "| ami/der/5spk | 1.0% | 2.0% | old-run | accept | " + note + " |\n"
    original = DOCUMENT.format(status="accept") + row
    report = make_report("run-5", {"ami/der/5spk": ("9.0%", "8.0%")})

    code, document = _limits(tmp_path, report, "--write", document_text=original)

    expected = "| ami/der/5spk | 9.0% | 8.0% | run-5 | accept | " + note + " |\n"
    assert code == 0
    assert document.read_text() == original.replace(row, expected)

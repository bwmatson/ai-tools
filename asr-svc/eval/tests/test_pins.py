"""The committed `config.toml` pins real revisions; `DATASETS.md` attributes each of them."""

import re
from pathlib import Path

from eval.config import COMMIT, Config, DatasetEntry, load_config
from eval.run import make_plan

EVAL_DIR = Path(__file__).resolve().parents[1]
CONFIG = EVAL_DIR / "config.toml"
DATASETS = EVAL_DIR / "DATASETS.md"
QUICK_BUDGET_MINUTES = 30
HEADING = re.compile(r"^## (.+?)\s*$", re.MULTILINE)
CARD_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _config() -> Config:
    return load_config(CONFIG)


def _sections() -> dict[str, str]:
    """`DATASETS.md` split at its `## <hub id>` headings."""
    text = DATASETS.read_text()
    headings = list(HEADING.finditer(text))
    ends = [h.start() for h in headings[1:]] + [len(text)]
    return {
        h.group(1).strip("` "): text[h.end() : end] for h, end in zip(headings, ends, strict=True)
    }


def _field(section: str, name: str) -> str:
    """The text after `<name>:` on a line of the section, bullet and bold markers ignored."""
    match = re.search(
        rf"^[-*\s]*\**{name}\**:\**\s*(.+?)\s*$", section, re.MULTILINE | re.IGNORECASE
    )
    assert match, f"no {name!r} line in {section!r}"
    return match.group(1)


def _entries() -> tuple[DatasetEntry, ...]:
    entries = _config().datasets
    assert entries
    return entries


def test_every_entry_loads_with_a_commit_revision_a_licence_and_a_gated_flag():
    for entry in _entries():
        assert COMMIT.fullmatch(entry.revision), entry.id
        assert entry.licence.strip(), entry.id
        assert isinstance(entry.gated, bool), entry.id


def test_every_entry_has_a_datasets_section_with_its_revision_licence_attribution_and_date():
    sections = _sections()

    for entry in _entries():
        assert entry.id in sections, f"no DATASETS.md section for {entry.id}"
        section = sections[entry.id]
        assert entry.revision in section, f"{entry.id}: section lacks revision {entry.revision}"
        assert _field(section, "licence"), entry.id
        assert _field(section, "attribution"), entry.id
        assert CARD_DATE.search(_field(section, "card checked")), entry.id


def test_every_section_of_datasets_md_is_a_pinned_entry():
    ids = {entry.id for entry in _entries()}

    assert set(_sections()) <= ids


def test_the_quick_profile_fits_30_minutes_of_audio_at_pace_1_by_its_own_estimate():
    config = _config()

    plan = make_plan(config.datasets, config.profiles["quick"], 1.0)

    assert plan.wall_clock_minutes <= QUICK_BUDGET_MINUTES

"""What a `run` sees: a config of two datasets, a fake hub holding a few rows of each, and a
fake service that answers every clip the same way.

The diarization set has a 3 s row and a 90 s row (cropped by the `quick` profile's 60 s);
the ASR set has a 3 s row.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ai_tools_shared.models.asr import FinalEvent
from eval.report.model import ConditionResult, ReportModel
from fakes.dataset_config import ASR_COLUMNS, PROFILES, valid_dataset, write_config
from fakes.fake_hub import FakeHub, asr_row, diarization_row
from fakes.fake_service import FakeService, ScriptedEvent, serve
from fakes.probe_service import SERVICE_KEY
from fakes.stepping_clock import FakeClock

DIARIZATION_ID = "diarizers-community/callhome"
ASR_ID = "openslr/librispeech_asr"
# What a report calls the sets: the hub id and the configuration `write_run_config` gives them.
DIARIZATION_KEY = f"{DIARIZATION_ID}/eng"
ASR_KEY = f"{ASR_ID}/clean"
LICENCES = {DIARIZATION_ID: "TalkBank terms of use", ASR_ID: "CC BY 4.0"}
# 4 clips of up to 60 s under `quick`, 40 of up to 600 s under `full`, 14 of 600 s under `big`.
PROFILES_WITH_BIG = PROFILES | {"big": {"clips_per_set": 7, "max_audio_s": 600}}
_SCRIPT = [
    ScriptedEvent(
        event=FinalEvent(id=1, text="hello world", start=0.0, end=1.5, speaker="speaker_0")
    )
]
_VERDICT_WORDS = re.compile(r"\b(pass|fail|good|bad|threshold)\w*", re.IGNORECASE)


def run_hub(*, gated: tuple[str, ...] = (), speakers: dict[str, int] | None = None) -> FakeHub:
    """`speakers` sets how many speakers a diarization row has (default 2)."""
    counts = {"d-short": 2, "d-long": 2} | (speakers or {})
    return FakeHub(
        {
            DIARIZATION_ID: [
                diarization_row("d-short", 3, counts["d-short"]),
                diarization_row("d-long", 90, counts["d-long"]),
            ],
            ASR_ID: [asr_row("a-short", 3, "hello world")],
        },
        gated=gated,
    )


def write_run_config(
    path: Path, *, gated: bool = False, asr_configs: tuple[str, ...] = ("clean",), verified=True
) -> Path:
    """The diarization set (`eng`) and one ASR entry per name in `asr_configs`, all of the
    same hub id when there are several."""
    datasets: list[dict[str, Any]] = [
        valid_dataset(gated=gated, licence=LICENCES[DIARIZATION_ID]),
        *(
            valid_dataset(
                id=ASR_ID,
                revision="e" * 40,
                config_name=config_name,
                split="test",
                role="asr",
                columns=ASR_COLUMNS,
                licence=LICENCES[ASR_ID],
                verified=verified,
            )
            for config_name in asr_configs
        ),
    ]
    return write_config(path, datasets, PROFILES_WITH_BIG)


def clock_options(clock: FakeClock) -> dict[str, Any]:
    """The `main` arguments that pace a run on `clock` instead of the wall clock."""
    return {"clock": clock, "sleep": clock.sleep}


@contextmanager
def serving_env(monkeypatch, **knobs: Any) -> Iterator[FakeService]:
    """A fake service on a free loopback port, with the tool's environment pointed at it."""
    monkeypatch.setenv("ASR_EVAL_API_KEY", SERVICE_KEY)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    with serve(FakeService(script=_SCRIPT, **knobs)) as service:
        monkeypatch.setenv("ASR_EVAL_URL", service.url)
        yield service


def only_run_dir(results_dir: Path) -> Path:
    runs = [path for path in results_dir.iterdir() if path.is_dir()]
    assert len(runs) == 1, runs
    return runs[0]


def read_report(run_dir: Path) -> ReportModel:
    return ReportModel.model_validate_json((run_dir / "report.json").read_text())


def verdict_words(text: str) -> list[str]:
    return [match.group() for match in _VERDICT_WORDS.finditer(text)]


def make_report(run_id: str, conditions: dict[str, tuple[str, str]]) -> ReportModel:
    """A report holding only conditions: id -> (streaming cell, file route cell)."""
    return ReportModel(
        run_id=run_id,
        conditions=[
            ConditionResult(id=id_, streaming=streaming, file_route=file_route)
            for id_, (streaming, file_route) in conditions.items()
        ],
    )


def write_report(directory: Path, report: ReportModel) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "report.json").write_text(report.model_dump_json())
    return directory

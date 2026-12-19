"""Dataset entries and `config.toml` files for tests, from one valid entry to copy and break.

The column names are the ones the `diarizers-community` datasets and LibriSpeech carry.
"""

import json
from pathlib import Path
from typing import Any

from eval.config import Config, DatasetEntry

DIARIZATION_COLUMNS = {
    "audio": "audio",
    "starts": "timestamps_start",
    "ends": "timestamps_end",
    "speakers": "speakers",
}
ASR_COLUMNS = {"audio": "audio", "text": "text"}
DURATION_BUCKETS_S = [10, 30, 120]
PROFILES: dict[str, dict[str, Any]] = {
    "quick": {"clips_per_set": 2, "max_audio_s": 60},
    "full": {"clips_per_set": 20, "max_audio_s": 600, "max_duration_s": 1800, "max_speakers": 6},
}


def valid_dataset(**overrides: Any) -> dict[str, Any]:
    """A diarization dataset's fields as `config.toml` writes them."""
    fields: dict[str, Any] = {
        "id": "diarizers-community/callhome",
        "revision": "c" * 40,
        "config_name": "eng",
        "split": "data",
        "role": "diarization",
        "columns": DIARIZATION_COLUMNS,
        "licence": "TalkBank terms of use",
        "gated": False,
        "verified": True,
    }
    return fields | overrides


def make_entry(**overrides: Any) -> DatasetEntry:
    return DatasetEntry.model_validate(valid_dataset(**overrides))


def make_config(entries: list[DatasetEntry], profiles: dict[str, Any] | None = None) -> Config:
    return Config.model_validate(
        {
            "seed": 7,
            "duration_buckets_s": DURATION_BUCKETS_S,
            "datasets": [entry.model_dump() for entry in entries],
            "profiles": profiles or PROFILES,
        }
    )


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    return json.dumps(value)


def _table(header: str, fields: dict[str, Any], *, array: bool = False) -> list[str]:
    scalars = {k: v for k, v in fields.items() if not isinstance(v, dict)}
    brackets = f"[[{header}]]" if array else f"[{header}]"
    lines = [brackets, *(f"{k} = {_value(v)}" for k, v in scalars.items())]
    for key, sub in fields.items():
        if isinstance(sub, dict):
            lines += ["", *_table(f"{header}.{key}", sub)]
    return lines


def write_config(
    path: Path,
    datasets: list[dict[str, Any]],
    profiles: dict[str, Any] | None = None,
    buckets: list[float] | None = None,
    seed: int = 7,
) -> Path:
    lines = [f"seed = {seed}", f"duration_buckets_s = {_value(buckets or DURATION_BUCKETS_S)}"]
    for dataset in datasets:
        lines += ["", *_table("datasets", dataset, array=True)]
    for name, profile in (profiles or PROFILES).items():
        lines += ["", *_table(f"profiles.{name}", profile)]
    path.write_text("\n".join(lines) + "\n")
    return path

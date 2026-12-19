import re
import tomllib
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    PositiveFloat,
    PositiveInt,
    ValidationError,
    field_validator,
    model_validator,
)

Role = Literal["asr", "diarization", "both"]

COMMIT = re.compile(r"[0-9a-f]{40}")
# The columns each role needs mapped.
NEEDED_COLUMNS: dict[str, tuple[str, ...]] = {
    "asr": ("audio", "text"),
    "diarization": ("audio", "starts", "ends", "speakers"),
    "both": ("audio", "text", "starts", "ends", "speakers"),
}


class ConfigError(ValueError):
    """The config cannot be used; the message names the dataset (or profile) and the field."""


class Columns(BaseModel):
    """Which dataset column holds what; the role decides which are needed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    audio: str
    text: str | None = None
    starts: str | None = None
    ends: str | None = None
    speakers: str | None = None


class DatasetEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    revision: str
    config_name: str | None = None
    split: str
    role: Role
    columns: Columns
    licence: str
    gated: bool
    verified: bool

    @property
    def key(self) -> str:
        """What names this set in a report: the hub id, and the configuration when there is one
        (`openslr/librispeech_asr/clean`), since two entries may share a hub id."""
        return f"{self.id}/{self.config_name}" if self.config_name else self.id

    @field_validator("revision")
    @classmethod
    def _commit_hash(cls, value: str) -> str:
        if not COMMIT.fullmatch(value):
            raise ValueError(f"{value!r} is not a 40-hex commit hash (a branch or tag is refused)")
        return value

    @model_validator(mode="after")
    def _columns_for_role(self) -> Self:
        for column in NEEDED_COLUMNS[self.role]:
            if getattr(self.columns, column) is None:
                raise ValueError(f"columns.{column} is needed for role {self.role!r}")
        return self


class Profile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    clips_per_set: PositiveInt
    max_audio_s: PositiveFloat
    max_duration_s: PositiveFloat | None = None
    max_speakers: PositiveInt | None = None


class Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    seed: int
    duration_buckets_s: tuple[float, ...]
    datasets: tuple[DatasetEntry, ...]
    profiles: dict[str, Profile]

    @field_validator("duration_buckets_s")
    @classmethod
    def _ascending(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if any(low >= high for low, high in zip(value, value[1:], strict=False)):
            raise ValueError("must be strictly ascending")
        return value


def _problems(error: ValidationError, raw: dict[str, Any]) -> str:
    lines = []
    for problem in error.errors():
        loc = problem["loc"]
        owner, field = "config", ".".join(map(str, loc))
        if loc[0] == "datasets" and len(loc) > 1 and isinstance(loc[1], int):
            owner = raw["datasets"][loc[1]].get("id", f"datasets[{loc[1]}]")
            field = ".".join(map(str, loc[2:]))
        elif loc[0] == "profiles" and len(loc) > 1:
            owner, field = f"profile {loc[1]}", ".".join(map(str, loc[2:]))
        lines.append(f"{owner}: {field + ': ' if field else ''}{problem['msg']}")
    return "; ".join(lines)


def load_config(path: Path) -> Config:
    try:
        raw = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {error}") from None
    try:
        return Config.model_validate(raw)
    except ValidationError as error:
        raise ConfigError(_problems(error, raw)) from None

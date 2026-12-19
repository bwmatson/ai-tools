"""`config.toml` pins datasets by commit and refuses what the run could not rely on."""

import copy
from pathlib import Path
from typing import Any

import pytest
from eval.config import ConfigError, load_config
from fakes.dataset_config import PROFILES, valid_dataset, write_config

DATASET_ID = "diarizers-community/callhome"


def _load(tmp_path: Path, dataset: dict[str, Any]):
    return load_config(write_config(tmp_path / "config.toml", [dataset]))


def _without(dataset: dict[str, Any], field: str) -> dict[str, Any]:
    return {key: value for key, value in dataset.items() if key != field}


def _error_for(tmp_path: Path, dataset: dict[str, Any]) -> str:
    with pytest.raises(ConfigError) as error:
        _load(tmp_path, dataset)
    return str(error.value)


def test_a_valid_config_loads_its_datasets_and_both_profiles(tmp_path):
    config = _load(tmp_path, valid_dataset())

    (entry,) = config.datasets
    assert (entry.id, entry.revision, entry.role, entry.gated, entry.verified) == (
        DATASET_ID,
        "c" * 40,
        "diarization",
        False,
        True,
    )
    assert entry.columns.speakers == "speakers"
    assert set(config.profiles) == {"quick", "full"}
    assert config.profiles["quick"].clips_per_set == PROFILES["quick"]["clips_per_set"]
    assert config.profiles["quick"].max_audio_s == 60
    assert config.profiles["quick"].max_duration_s is None
    assert config.profiles["full"].clips_per_set == PROFILES["full"]["clips_per_set"]
    assert config.profiles["full"].max_audio_s == 600
    assert config.profiles["full"].max_speakers == 6


@pytest.mark.parametrize("revision", ["main", "v1.0", "abc1234", "c" * 39, "z" * 40])
def test_a_revision_that_is_not_a_commit_hash_fails_naming_the_dataset_and_field(
    tmp_path, revision
):
    message = _error_for(tmp_path, valid_dataset(revision=revision))

    assert DATASET_ID in message
    assert "revision" in message


def test_a_missing_licence_fails_naming_the_dataset_and_field(tmp_path):
    message = _error_for(tmp_path, _without(valid_dataset(), "licence"))

    assert DATASET_ID in message
    assert "licence" in message


def test_an_unknown_role_fails_naming_the_dataset_and_field(tmp_path):
    message = _error_for(tmp_path, valid_dataset(role="speech"))

    assert DATASET_ID in message
    assert "role" in message


@pytest.mark.parametrize(
    ("role", "missing"),
    [
        ("diarization", "speakers"),
        ("diarization", "starts"),
        ("diarization", "ends"),
        ("asr", "text"),
        ("both", "text"),
        ("both", "speakers"),
    ],
)
def test_a_column_mapping_missing_a_column_its_role_needs_fails_naming_both(
    tmp_path, role, missing
):
    columns = {
        "audio": "audio",
        "text": "text",
        "starts": "timestamps_start",
        "ends": "timestamps_end",
        "speakers": "speakers",
    }
    columns = {key: value for key, value in columns.items() if key != missing}

    message = _error_for(tmp_path, valid_dataset(role=role, columns=columns))

    assert DATASET_ID in message
    assert missing in message


def test_a_misspelt_key_fails_naming_the_dataset_and_the_key(tmp_path):
    message = _error_for(tmp_path, valid_dataset(confg_name="eng"))

    assert DATASET_ID in message
    assert "confg_name" in message


def test_a_misspelt_profile_limit_fails_naming_the_profile_and_the_key(tmp_path):
    profiles = {"quick": {"clips_per_set": 2, "max_audio_s": 60, "max_speaker": 2}}
    path = write_config(tmp_path / "config.toml", [valid_dataset()], profiles)

    with pytest.raises(ConfigError) as error:
        load_config(path)

    assert "quick" in str(error.value)
    assert "max_speaker" in str(error.value)


@pytest.mark.parametrize("buckets", [[30, 10, 120], [10, 10, 30]])
def test_duration_buckets_that_do_not_strictly_ascend_fail(tmp_path, buckets):
    path = write_config(tmp_path / "config.toml", [valid_dataset()], buckets=buckets)

    with pytest.raises(ConfigError) as error:
        load_config(path)

    assert "duration_buckets_s" in str(error.value)


@pytest.mark.parametrize(
    "profile",
    [
        {"clips_per_set": 0, "max_audio_s": 60},
        {"clips_per_set": 2, "max_audio_s": -1},
        {"clips_per_set": 2, "max_audio_s": 60, "max_speakers": 0},
    ],
)
def test_a_profile_limit_of_zero_or_less_fails_naming_the_profile(tmp_path, profile):
    path = write_config(tmp_path / "config.toml", [valid_dataset()], {"quick": profile})

    with pytest.raises(ConfigError) as error:
        load_config(path)

    assert "quick" in str(error.value)


def test_the_error_names_the_dataset_that_is_wrong_among_several(tmp_path):
    good = valid_dataset()
    bad = copy.deepcopy(valid_dataset(id="diarizers-community/ami", revision="main"))

    with pytest.raises(ConfigError) as error:
        load_config(write_config(tmp_path / "config.toml", [good, bad]))

    assert "diarizers-community/ami" in str(error.value)
    assert DATASET_ID not in str(error.value)

"""asr-svc's settings (asr-streaming-service change, task 1.2): every setting
the design names loads from the environment with its default, a model
repository id without a pinned commit revision fails validation, and nothing
under src/ reads the environment directly."""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from src.settings import Settings

SRC = Path(__file__).resolve().parent.parent / "src"

DEFAULTS = {
    "asr_start_timeout_s": 10,
    "asr_idle_timeout_s": 15,
    "asr_speech_idle_timeout_s": 60,
    "asr_max_session_s": 3600,
    "asr_ping_interval_s": 20,
    "asr_max_live_sessions": 2,
    "asr_max_speakers": 8,
    "asr_model_id": "nvidia/nemotron-speech-streaming-en-0.6b",
    "asr_diarizer_model_id": "nvidia/Nemotron-3-Diarization",
}


def test_every_setting_has_the_documented_default(settings):
    for name, default in DEFAULTS.items():
        assert getattr(settings, name) == default, name


def test_the_pinned_revisions_load_from_the_environment(settings, asr_revision, diarizer_revision):
    assert settings.asr_model_revision == asr_revision
    assert settings.asr_diarizer_revision == diarizer_revision


@pytest.mark.parametrize(
    ("env_name", "field", "raw", "expected"),
    [
        ("ASR_START_TIMEOUT_S", "asr_start_timeout_s", "3", 3),
        ("ASR_IDLE_TIMEOUT_S", "asr_idle_timeout_s", "4", 4),
        ("ASR_SPEECH_IDLE_TIMEOUT_S", "asr_speech_idle_timeout_s", "0", 0),
        ("ASR_MAX_SESSION_S", "asr_max_session_s", "120", 120),
        ("ASR_PING_INTERVAL_S", "asr_ping_interval_s", "5", 5),
        ("ASR_MAX_LIVE_SESSIONS", "asr_max_live_sessions", "1", 1),
        ("ASR_MAX_SPEAKERS", "asr_max_speakers", "4", 4),
        ("ASR_MODEL_ID", "asr_model_id", "example/asr", "example/asr"),
        ("ASR_DIARIZER_MODEL_ID", "asr_diarizer_model_id", "example/diar", "example/diar"),
    ],
)
def test_a_setting_is_read_from_its_environment_variable(
    settings, monkeypatch, env_name, field, raw, expected
):
    monkeypatch.setenv(env_name, raw)

    assert getattr(Settings(_env_file=None), field) == expected


@pytest.mark.parametrize("env_name", ["ASR_MODEL_REVISION", "ASR_DIARIZER_REVISION"])
def test_a_model_without_a_revision_fails_validation_naming_the_setting(
    settings, monkeypatch, env_name
):
    monkeypatch.delenv(env_name)

    with pytest.raises(ValidationError) as excinfo:
        Settings(_env_file=None)

    assert env_name.lower() in str(excinfo.value)


@pytest.mark.parametrize("env_name", ["ASR_MODEL_REVISION", "ASR_DIARIZER_REVISION"])
@pytest.mark.parametrize("revision", ["main", "v1.0", "refs/pr/3", "abc123", ""])
def test_a_branch_name_or_short_hash_is_not_a_pinned_revision(
    settings, monkeypatch, env_name, revision
):
    monkeypatch.setenv(env_name, revision)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_no_module_under_src_reads_the_environment_directly():
    modules = {path.relative_to(SRC).as_posix() for path in SRC.rglob("*.py")}
    # The modules task 1.4 adds must exist, or this scan checks nothing.
    assert {"main.py", "settings.py", "auth.py", "routes/health.py"} <= modules

    offenders = [
        module
        for module in sorted(modules)
        if re.search(r"os\.environ|os\.getenv|\bgetenv\b", (SRC / module).read_text())
    ]
    assert offenders == []

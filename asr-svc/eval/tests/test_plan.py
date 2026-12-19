"""`run` prints its plan before downloading and refuses one over 60 minutes of audio."""

import pytest
from eval.cli import main
from fakes.run_world import (
    ASR_ID,
    DIARIZATION_ID,
    clock_options,
    only_run_dir,
    read_report,
    run_hub,
    serving_env,
    write_run_config,
)
from fakes.stepping_clock import FakeClock


def _dry_run(monkeypatch, tmp_path, capsys, *profile):
    """The plan `run --dry-run` prints, and the hub and service it left untouched."""
    config = write_run_config(tmp_path / "config.toml")
    hub = run_hub()
    with serving_env(monkeypatch) as service:
        code = main(["run", "--config", str(config), "--dry-run", *profile], hub=hub)
    assert code == 0
    assert hub.rows_requested == []
    assert hub.rows_fetched == []
    assert service.received == []
    assert service.file_requests == []
    return capsys.readouterr().out


def test_the_quick_plan_states_clips_minutes_estimate_and_datasets(
    monkeypatch, results_dir, tmp_path, capsys
):
    plan = _dry_run(monkeypatch, tmp_path, capsys, "--profile", "quick")

    # Two sets of 2 clips, each up to 60 s.
    assert "clips: 4" in plan
    assert "audio minutes: 4.0" in plan
    assert "estimated wall clock" in plan
    assert DIARIZATION_ID in plan
    assert ASR_ID in plan


def test_the_full_plan_states_its_own_numbers(monkeypatch, results_dir, tmp_path, capsys):
    plan = _dry_run(monkeypatch, tmp_path, capsys, "--profile", "full")

    # Two sets of 20 clips, each up to 600 s.
    assert "clips: 40" in plan
    assert "audio minutes: 400.0" in plan
    assert "estimated wall clock" in plan


def test_without_a_profile_the_quick_one_is_used(monkeypatch, results_dir, tmp_path, capsys):
    default = _dry_run(monkeypatch, tmp_path, capsys)
    quick = _dry_run(monkeypatch, tmp_path, capsys, "--profile", "quick")

    assert default == quick


def test_a_plan_over_60_minutes_is_refused_without_yes_before_anything_is_fetched(
    monkeypatch, results_dir, tmp_path, capsys
):
    config = write_run_config(tmp_path / "config.toml")
    hub = run_hub()
    with serving_env(monkeypatch) as service:
        code = main(["run", "--config", str(config), "--profile", "full"], hub=hub)

    err = capsys.readouterr().err
    assert code != 0
    assert "--yes" in err
    assert "60" in err
    assert hub.rows_requested == []
    assert hub.rows_fetched == []
    assert service.received == []
    assert service.file_requests == []
    assert not results_dir.exists() or not list(results_dir.iterdir())


def test_yes_lets_a_plan_over_60_minutes_run(monkeypatch, results_dir, tmp_path):
    config = write_run_config(tmp_path / "config.toml")
    with serving_env(monkeypatch):
        code = main(
            ["run", "--config", str(config), "--profile", "big", "--yes"],
            hub=run_hub(),
            **clock_options(FakeClock()),
        )

    assert code == 0
    assert read_report(only_run_dir(results_dir)).profile == "big"


def test_a_pace_other_than_1_is_recorded_and_marks_latency_not_comparable(
    monkeypatch, results_dir, tmp_path
):
    config = write_run_config(tmp_path / "config.toml")
    with serving_env(monkeypatch):
        main(
            ["run", "--config", str(config), "--pace", "50"],
            hub=run_hub(),
            **clock_options(FakeClock()),
        )

    run_dir = only_run_dir(results_dir)
    report = read_report(run_dir)
    assert report.pace == 50.0
    assert report.latency_comparable is False
    assert "not comparable" in (run_dir / "summary.md").read_text().lower()


@pytest.mark.parametrize("pace", ["0", "-1", "nan", "inf"])
@pytest.mark.parametrize("extra", [[], ["--dry-run"]], ids=["run", "dry run"])
def test_a_pace_that_is_not_above_zero_is_a_configuration_error_before_the_service_is_asked(
    monkeypatch, results_dir, tmp_path, capsys, pace, extra
):
    config = write_run_config(tmp_path / "config.toml")
    hub = run_hub()
    with serving_env(monkeypatch) as service:
        code = main(["run", "--config", str(config), "--pace", pace, *extra], hub=hub)

    err = capsys.readouterr().err
    assert code == 2
    assert err.count("\n") == 1
    assert "--pace" in err
    assert hub.access_checked == []
    assert hub.rows_requested == []
    assert service.received == []
    assert service.file_requests == []

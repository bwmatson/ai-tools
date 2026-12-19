"""A run against the fake service and the fake hub writes `report.json` and `summary.md`."""

import httpx2
import pytest
from ai_tools_shared.models.asr import TranscriptSegment, VerboseTranscriptionResponse
from eval.cli import main
from fakes.fake_hub import FakeHub
from fakes.probe_service import MODELS, SERVICE_KEY
from fakes.run_world import (
    ASR_ID,
    ASR_KEY,
    DIARIZATION_ID,
    DIARIZATION_KEY,
    LICENCES,
    clock_options,
    only_run_dir,
    read_report,
    run_hub,
    serving_env,
    verdict_words,
    write_run_config,
)
from fakes.stepping_clock import FakeClock

ALL_CLIPS = {(DIARIZATION_KEY, "d-short"), (DIARIZATION_KEY, "d-long"), (ASR_KEY, "a-short")}


def _run(monkeypatch, tmp_path, *extra, hub=None, gated=False, config=None, **service_knobs):
    config = config or write_run_config(tmp_path / "config.toml", gated=gated)
    hub = hub or run_hub()
    clock = FakeClock()
    with serving_env(monkeypatch, **service_knobs) as service:
        code = main(["run", "--config", str(config), *extra], hub=hub, **clock_options(clock))
    return code, service, hub


def _measures(report, key):
    return next(m for m in report.measures if m.dataset_id == key)


def _condition(report, id_):
    return next(c for c in report.conditions if c.id == id_)


def test_a_run_writes_a_report_that_parses_and_names_what_was_measured(
    monkeypatch, results_dir, tmp_path
):
    code, service, _ = _run(monkeypatch, tmp_path)

    run_dir = only_run_dir(results_dir)
    report = read_report(run_dir)
    assert code == 0
    assert report.run_id == run_dir.name
    assert report.profile == "quick"
    assert report.pace == 1.0
    assert report.latency_comparable is True
    assert report.service_url == service.url
    assert [(m.id, m.revision) for m in report.models] == [(m["id"], m["revision"]) for m in MODELS]
    assert {(d.id, d.revision) for d in report.datasets} == {
        (DIARIZATION_ID, "c" * 40),
        (ASR_ID, "e" * 40),
    }
    assert {(c.dataset_id, c.row_id) for c in report.clips} == ALL_CLIPS
    assert report.failed == []
    assert report.not_run == []


def test_each_route_is_measured_against_what_it_returned(monkeypatch, results_dir, tmp_path):
    # The stream says "hello world" and the reference is "hello world"; the file route says
    # "hello there", one word in two wrong.
    file_response = VerboseTranscriptionResponse(
        text="hello there",
        duration=3.0,
        segments=[TranscriptSegment(start=0.0, end=3.0, text="hello there", speaker="speaker_0")],
    )

    _run(monkeypatch, tmp_path, file_response=file_response)

    report = read_report(only_run_dir(results_dir))
    wer = _condition(report, f"{ASR_KEY}/wer/all")
    assert (wer.streaming, wer.file_route) == ("0.0%", "50.0%")
    clip = next(c for c in report.clips if c.row_id == "a-short")
    assert clip.streaming and clip.streaming.wer == 0.0
    assert clip.file and clip.file.wer == 0.5
    assert clip.real_time_factor is not None
    assert clip.streaming_tail_s is not None
    by_bucket = _measures(report, ASR_KEY).wer_file.by_bucket
    assert {name: cell.wer for name, cell in by_bucket.items()} == {"under 10 s": 0.5}


def test_a_set_without_a_transcript_has_no_wer_and_one_with_speakers_has_a_der(
    monkeypatch, results_dir, tmp_path
):
    _run(monkeypatch, tmp_path)

    report = read_report(only_run_dir(results_dir))
    diarization = _measures(report, DIARIZATION_KEY)
    assert diarization.wer_streaming is None
    assert diarization.der_streaming is not None
    assert diarization.der_file is not None
    assert _measures(report, ASR_KEY).der_streaming is None
    assert f"{DIARIZATION_KEY}/der/all" in {c.id for c in report.conditions}
    assert f"{DIARIZATION_KEY}/der/2spk" in {c.id for c in report.conditions}


def test_the_two_routes_are_compared_over_the_clips_both_completed(
    monkeypatch, results_dir, tmp_path
):
    _run(monkeypatch, tmp_path)

    report = read_report(only_run_dir(results_dir))
    assert _measures(report, ASR_KEY).comparison.clips == 1
    assert _measures(report, DIARIZATION_KEY).comparison.clips == 2


def test_speakers_found_are_tabled_against_the_true_count_for_each_route(
    monkeypatch, results_dir, tmp_path
):
    # The stream's `done` says 2; the file route's segments carry one label.
    _run(monkeypatch, tmp_path)

    measures = _measures(read_report(only_run_dir(results_dir)), DIARIZATION_KEY)
    assert measures.speakers_streaming.table == {2: {2: 2}}
    assert measures.speakers_file.table == {2: {1: 2}}
    assert measures.speakers_file.mean_absolute_error == 1.0


def test_the_file_route_real_time_factor_and_the_streaming_tail_are_summarised(
    monkeypatch, results_dir, tmp_path
):
    _run(monkeypatch, tmp_path)

    measures = _measures(read_report(only_run_dir(results_dir)), DIARIZATION_KEY)
    assert measures.real_time_factor is not None
    assert measures.streaming_tail_s is not None
    assert measures.latency is not None
    assert measures.latency.comparable is True


def test_a_clip_with_one_speaker_is_in_der_all_and_in_no_per_count_condition(
    monkeypatch, results_dir, tmp_path
):
    hub = run_hub(speakers={"d-short": 1, "d-long": 1})

    _run(monkeypatch, tmp_path, hub=hub)

    ids = {c.id for c in read_report(only_run_dir(results_dir)).conditions}
    assert f"{DIARIZATION_KEY}/der/all" in ids
    assert not [i for i in ids if i.startswith(f"{DIARIZATION_KEY}/der/") and i.endswith("spk")]


def test_the_summary_names_the_model_revisions_and_the_report_never_holds_the_key(
    monkeypatch, results_dir, tmp_path
):
    _run(monkeypatch, tmp_path)

    run_dir = only_run_dir(results_dir)
    summary = (run_dir / "summary.md").read_text()
    for model in MODELS:
        assert model["id"] in summary
        assert model["revision"] in summary
    for name in ("report.json", "summary.md"):
        assert SERVICE_KEY not in (run_dir / name).read_text()


def test_the_summary_tables_the_measures_not_only_the_conditions(
    monkeypatch, results_dir, tmp_path
):
    _run(monkeypatch, tmp_path)

    summary = (only_run_dir(results_dir) / "summary.md").read_text()
    for heading in (
        "Word error rate by duration bucket",
        "Diarization error rate",
        "Speakers found against true",
        "Streaming against the file route",
        "Clips",
    ):
        assert f"## {heading}" in summary
    assert "under 10 s" in summary
    assert "False alarm" in summary
    assert "a-short" in summary


def test_a_recording_cropped_to_the_profile_is_marked_in_both_files(
    monkeypatch, results_dir, tmp_path
):
    _run(monkeypatch, tmp_path)

    run_dir = only_run_dir(results_dir)
    report = read_report(run_dir)
    assert {c.row_id for c in report.clips if c.cropped} == {"d-long"}
    summary = (run_dir / "summary.md").read_text()
    assert "cropped" in summary.lower()
    assert "d-long" in summary


def test_both_files_carry_the_attribution_of_every_set_used(monkeypatch, results_dir, tmp_path):
    _run(monkeypatch, tmp_path)

    run_dir = only_run_dir(results_dir)
    attributions = "\n".join(read_report(run_dir).attributions)
    summary = (run_dir / "summary.md").read_text()
    for dataset_id, licence in LICENCES.items():
        for text in (attributions, summary):
            assert dataset_id in text
            assert licence in text


@pytest.mark.parametrize(
    ("service_knobs", "config_kwargs"),
    [({}, {}), ({"file_status": 413}, {}), ({}, {"verified": False})],
    ids=["complete", "refused", "unverified set skipped"],
)
def test_the_summary_has_no_verdict_wording(
    monkeypatch, results_dir, tmp_path, service_knobs, config_kwargs
):
    config = write_run_config(tmp_path / "config.toml", **config_kwargs)

    _run(monkeypatch, tmp_path, config=config, **service_knobs)

    summary = (only_run_dir(results_dir) / "summary.md").read_text()
    assert summary.strip()
    assert verdict_words(summary) == []
    if config_kwargs:
        assert "--include-unverified" in summary


@pytest.mark.parametrize(
    ("service_knobs", "route", "code"),
    [({"file_status": 413}, "file", 413), ({"close_on_connect": 1011}, "streaming", 1011)],
    ids=["file route refuses", "stream closes"],
)
def test_a_clip_that_fails_on_a_route_is_recorded_with_its_code_and_the_run_goes_on(
    monkeypatch, results_dir, tmp_path, service_knobs, route, code
):
    exit_code, _, _ = _run(monkeypatch, tmp_path, **service_knobs)

    report = read_report(only_run_dir(results_dir))
    assert exit_code == 0
    assert {(f.dataset_id, f.row_id) for f in report.failed} == ALL_CLIPS
    assert {(f.route, f.code) for f in report.failed} == {(route, code)}
    assert {(c.dataset_id, c.row_id) for c in report.clips} == ALL_CLIPS
    # Nothing is compared when one route never completed.
    assert all(m.comparison is None for m in report.measures)


def test_a_skipped_dataset_is_a_not_run_entry_in_both_files_and_nothing_of_it_is_fetched(
    monkeypatch, results_dir, tmp_path
):
    hub = run_hub(gated=(DIARIZATION_ID,))

    code, _, _ = _run(monkeypatch, tmp_path, "--skip-inaccessible", hub=hub, gated=True)

    run_dir = only_run_dir(results_dir)
    report = read_report(run_dir)
    assert code == 0
    assert [n.dataset_id for n in report.not_run] == [DIARIZATION_ID]
    assert DIARIZATION_ID in (run_dir / "summary.md").read_text()
    assert {c.dataset_id for c in report.clips} == {ASR_KEY}
    assert all(dataset_id != DIARIZATION_ID for dataset_id, _ in hub.rows_fetched)


class _DroppingHub(FakeHub):
    """Answers the access check, then loses the connection when asked for a set's rows."""

    def __init__(self, rows, dropped: str) -> None:
        super().__init__(rows)
        self._dropped = dropped

    def rows(self, entry, token):
        if entry.id == self._dropped:
            raise httpx2.ConnectError("connection reset")
        return super().rows(entry, token)


def test_a_hub_that_drops_mid_run_leaves_that_set_not_run_and_the_report_written(
    monkeypatch, results_dir, tmp_path
):
    hub = _DroppingHub(run_hub()._rows, dropped=DIARIZATION_ID)

    code, _, _ = _run(monkeypatch, tmp_path, hub=hub)

    run_dir = only_run_dir(results_dir)
    report = read_report(run_dir)
    assert code == 0
    assert [n.dataset_id for n in report.not_run] == [DIARIZATION_ID]
    assert {c.dataset_id for c in report.clips} == {ASR_KEY}
    assert DIARIZATION_KEY in (run_dir / "summary.md").read_text()


def test_two_entries_of_one_hub_id_are_kept_apart_in_the_report_and_the_limits_document(
    monkeypatch, results_dir, tmp_path
):
    config = write_run_config(tmp_path / "config.toml", asr_configs=("clean", "other"))

    _run(monkeypatch, tmp_path, config=config)
    run_dir = only_run_dir(results_dir)
    document = tmp_path / "limits.md"
    code = main(["limits", "--run", str(run_dir), "--document", str(document), "--write"])

    report = read_report(run_dir)
    ids = [c.id for c in report.conditions]
    clean, other = f"{ASR_ID}/clean/wer/all", f"{ASR_ID}/other/wer/all"
    assert code == 0
    assert len(ids) == len(set(ids))
    assert {clean, other} <= set(ids)
    assert {m.dataset_id for m in report.measures} >= {f"{ASR_ID}/clean", f"{ASR_ID}/other"}
    rows = [line for line in document.read_text().splitlines() if line.startswith("|")][2:]
    assert sorted(row.split("|")[1].strip() for row in rows) == sorted(ids)

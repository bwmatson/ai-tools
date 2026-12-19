"""A profile picks the same clips from the same pins, and long recordings are cropped."""

import bisect

import numpy as np
import pytest
from eval.config import Profile
from eval.datasets import selection
from eval.datasets.selection import select_clips
from fakes.dataset_config import ASR_COLUMNS, DIARIZATION_COLUMNS, make_config, make_entry
from fakes.fake_hub import SAMPLE_RATE, FakeHub, asr_row, diarization_row

ENTRY = make_entry()
CONFIG = make_config([ENTRY])
# Four rows in each of the three duration buckets below 120 s (edges 10, 30, 120).
DURATIONS = [5, 6, 7, 8, 15, 16, 17, 18, 40, 50, 60, 70]
ROWS = [diarization_row(f"row-{i:02d}", d) for i, d in enumerate(DURATIONS)]


def _profile(clips: int, **limits) -> Profile:
    return Profile(clips_per_set=clips, max_audio_s=600, **limits)


def _bucket(duration_s: float) -> int:
    return bisect.bisect(CONFIG.duration_buckets_s, duration_s)


def _ids(hub: FakeHub, clips: int, **limits) -> list[str]:
    selected = select_clips(CONFIG, ENTRY, _profile(clips, **limits), hub)
    return [clip.row_id for clip in selected]


def test_the_same_pins_give_the_same_clips_twice_at_the_pinned_revision():
    first = FakeHub({ENTRY.id: ROWS})
    second = FakeHub({ENTRY.id: ROWS})

    assert _ids(first, 2) == _ids(second, 2)
    assert len(_ids(FakeHub({ENTRY.id: ROWS}), 2)) == 2
    assert first.rows_requested == [(ENTRY.id, ENTRY.revision)]


def test_the_order_the_hub_serves_rows_in_does_not_change_the_clips():
    forward = FakeHub({ENTRY.id: ROWS})
    backward = FakeHub({ENTRY.id: ROWS[::-1]})

    assert _ids(forward, 5) == _ids(backward, 5)


@pytest.mark.parametrize("clips", [2, 3])
def test_the_round_robin_takes_one_clip_per_bucket_where_buckets_allow(clips):
    selected = select_clips(CONFIG, ENTRY, _profile(clips), FakeHub({ENTRY.id: ROWS}))

    assert len({_bucket(clip.duration_s) for clip in selected}) == clips


def test_the_round_robin_goes_round_again_when_there_are_more_clips_than_buckets():
    selected = select_clips(CONFIG, ENTRY, _profile(6), FakeHub({ENTRY.id: ROWS}))

    buckets = [_bucket(clip.duration_s) for clip in selected]
    assert sorted(buckets) == [0, 0, 1, 1, 2, 2]


def test_a_bucket_that_runs_out_leaves_the_rest_to_the_others():
    rows = [diarization_row(f"row-{i}", d) for i, d in enumerate([5, 6, 7, 40, 50])]

    selected = select_clips(CONFIG, ENTRY, _profile(4), FakeHub({ENTRY.id: rows}))

    assert len(selected) == 4
    assert len({clip.row_id for clip in selected}) == 4


def test_fewer_rows_than_the_profile_asks_for_gives_all_of_them():
    assert len(_ids(FakeHub({ENTRY.id: ROWS}), 50)) == len(ROWS)


def test_the_duration_limit_leaves_out_longer_recordings():
    rows = [*ROWS, diarization_row("row-long", 500)]

    ids = _ids(FakeHub({ENTRY.id: rows}), 50, max_duration_s=100)

    assert "row-long" not in ids
    assert len(ids) == len(ROWS)


def test_the_speaker_limit_leaves_out_recordings_with_more_speakers():
    rows = [
        diarization_row("row-a", 20, speakers=2),
        diarization_row("row-b", 20, speakers=4),
        diarization_row("row-c", 20, speakers=3),
    ]

    assert _ids(FakeHub({ENTRY.id: rows}), 50, max_speakers=2) == ["row-a"]


def test_a_20_minute_row_is_cropped_to_the_window_with_its_segments_clipped():
    rows = [diarization_row("row-long", 1200), diarization_row("row-short", 30)]
    hub = FakeHub({ENTRY.id: rows})
    profile = Profile(clips_per_set=2, max_audio_s=60)

    clips = {c.row_id: c for c in select_clips(CONFIG, ENTRY, profile, hub)}

    long, short = clips["row-long"], clips["row-short"]
    assert long.cropped
    assert long.duration_s == 60
    assert len(long.audio) == 60 * SAMPLE_RATE
    assert long.segments
    assert all(0 <= s.start < s.end <= 60 for s in long.segments)
    assert {s.speaker for s in long.segments} <= {"speaker_0", "speaker_1"}
    assert not short.cropped
    assert short.duration_s == 30
    assert short.segments[-1].end == pytest.approx(30)


def test_a_diarization_only_row_has_segments_and_no_transcript():
    (clip,) = select_clips(CONFIG, ENTRY, _profile(1), FakeHub({ENTRY.id: [ROWS[0]]}))

    assert clip.text is None
    assert clip.dataset_id == ENTRY.id
    assert len({s.speaker for s in clip.segments}) == 2
    assert clip.sample_rate == SAMPLE_RATE


def test_selecting_two_clips_from_twelve_rows_decodes_exactly_two(monkeypatch):
    decoded = []
    real_read = selection.soundfile.read

    def counting_read(*args, **kwargs):
        decoded.append(args[0])
        return real_read(*args, **kwargs)

    monkeypatch.setattr(selection.soundfile, "read", counting_read)
    hub = FakeHub({ENTRY.id: ROWS})

    clips = select_clips(CONFIG, ENTRY, _profile(2), hub)

    assert len(clips) == 2
    assert len(decoded) == 2
    assert [row_id for _, row_id in hub.rows_fetched] == [clip.row_id for clip in clips]
    assert all(clip.audio.dtype == np.float32 for clip in clips)


def test_an_asr_row_longer_than_the_window_is_left_out_and_takes_no_slot():
    asr = make_entry(
        id="openslr/librispeech_asr", role="asr", columns=ASR_COLUMNS, config_name="clean"
    )
    rows = [asr_row("row-long", 1200, "a long talk"), asr_row("row-short", 10, "a short one")]
    profile = Profile(clips_per_set=2, max_audio_s=60)

    clips = select_clips(CONFIG, asr, profile, FakeHub({asr.id: rows}))

    assert [clip.row_id for clip in clips] == ["row-short"]
    assert clips[0].text == "a short one"
    assert not clips[0].cropped


def test_a_row_with_speakers_and_a_transcript_is_cropped_and_loses_only_the_transcript():
    both = make_entry(role="both", columns={**DIARIZATION_COLUMNS, "text": "text"})
    row = diarization_row("row-long", 1200)
    row = row.model_copy(update={"columns": {**row.columns, "text": "a long talk"}})
    profile = Profile(clips_per_set=1, max_audio_s=60)

    (clip,) = select_clips(CONFIG, both, profile, FakeHub({both.id: [row]}))

    assert clip.cropped
    assert clip.text is None
    assert clip.segments


def test_an_asr_row_has_its_transcript_and_no_speaker_segments():
    asr = make_entry(
        id="openslr/librispeech_asr", role="asr", columns=ASR_COLUMNS, config_name="clean"
    )
    rows = [asr_row("1272-128104-0000", 6, "mister quilter is the apostle")]

    (clip,) = select_clips(CONFIG, asr, _profile(1), FakeHub({asr.id: rows}))

    assert clip.text == "mister quilter is the apostle"
    assert clip.segments == ()

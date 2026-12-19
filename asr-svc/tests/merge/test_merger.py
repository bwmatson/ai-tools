"""The merger: text and speaker activity joined into labelled events
(asr-streaming-service tasks 5.1, 5.2, 5.3).

Activity is synthetic, in the shape of the diarizer's output: frames of 10 ms,
eight columns, one per speaker slot."""

import pytest
from ai_tools_shared.models.asr import CloseCode, ErrorEvent, FinalEvent, RelabelEvent, StartedEvent
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import START, collect, receive_event, speaker_zero_activity, words
from fastapi.testclient import TestClient
from src.backends.base import ActivityChunk
from src.merge.merger import Merger

FRAME_MS = 10
COLUMNS = 8


def frames(seconds: float, **levels: float) -> list[list[float]]:
    """`seconds` of frames; `c3=0.9` makes column 3 that active throughout."""
    row = [0.0] * COLUMNS
    for name, level in levels.items():
        row[int(name[1:])] = level
    return [list(row) for _ in range(round(seconds * 1000 / FRAME_MS))]


def activity(*spans: list[list[float]], start_frame: int | None = None) -> ActivityChunk:
    rows = [row for span in spans for row in span]
    return ActivityChunk(frame_ms=FRAME_MS, rows=rows, start_frame=start_frame)


def finals(events) -> list[FinalEvent]:
    return [e for e in events if isinstance(e, FinalEvent)]


def test_text_in_each_speakers_interval_gets_that_speakers_label():
    merger = Merger(max_speakers=8)
    released = merger.add_activity(activity(frames(4, c0=0.9), frames(4, c1=0.9)))
    released += merger.submit(0, "first", 1.0, 3.0)
    released += merger.submit(1, "second", 5.0, 7.0)

    assert [(e.id, e.speaker) for e in finals(released)] == [(0, "speaker_0"), (1, "speaker_1")]
    assert merger.speakers == 2


def test_labels_follow_first_appearance_not_channel_index():
    merger = Merger(max_speakers=8)
    # The first to speak is in column 3, the second in column 0.
    released = merger.add_activity(activity(frames(4, c3=0.9), frames(4, c0=0.9)))
    released += merger.submit(0, "first", 1.0, 3.0)
    released += merger.submit(1, "second", 5.0, 7.0)

    assert [e.speaker for e in finals(released)] == ["speaker_0", "speaker_1"]


def test_overlap_goes_to_the_speaker_with_the_greater_summed_activity():
    merger = Merger(max_speakers=8)
    released = merger.add_activity(
        activity(frames(2, c1=0.9), frames(1, c0=0.7, c1=0.4))  # column 0 speaks second
    )
    released += merger.submit(0, "alone", 0.0, 2.0)
    released += merger.submit(1, "overlap", 2.0, 3.0)

    first, second = finals(released)
    assert first.speaker == "speaker_0"  # column 1
    assert second.speaker == "speaker_1"  # column 0: 0.7 against 0.4


def test_a_tie_goes_to_the_speaker_who_appeared_first():
    merger = Merger(max_speakers=8)
    released = merger.add_activity(activity(frames(2, c1=0.9), frames(1, c0=0.5, c1=0.5)))
    released += merger.submit(0, "alone", 0.0, 2.0)
    released += merger.submit(1, "tie", 2.0, 3.0)

    assert [e.speaker for e in finals(released)] == ["speaker_0", "speaker_0"]


def test_a_lower_cap_is_respected():
    merger = Merger(max_speakers=2)
    # Column 0 never speaks, so no label is already taken for it.
    released = merger.add_activity(
        activity(frames(1, c1=0.9), frames(1, c2=0.9), frames(1, c3=0.9))
    )
    for i, (start, end) in enumerate([(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)]):
        released += merger.submit(i, f"t{i}", start, end)

    assert {e.speaker for e in finals(released)} <= {"speaker_0", "speaker_1"}
    assert merger.speakers == 2


def test_a_final_over_no_activity_reuses_a_label_and_counts_no_new_speaker():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(1, c3=0.9)))
    merger.submit(0, "heard", 0.0, 1.0)
    merger.submit(1, "past the diarizer", 1.0, 2.0)

    (tail,) = finals(merger.flush())

    assert tail.speaker == "speaker_0"
    assert merger.speakers == 1


def test_a_revision_relabels_only_the_finals_it_reaches():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(1, c0=0.9), frames(1, c0=0.4, c1=0.6)))
    merger.submit(0, "one", 0.0, 1.0)
    merger.submit(1, "two", 1.0, 2.0)

    after_both = merger.add_activity(activity(frames(1, c0=0.9), start_frame=200))
    over_the_second = merger.add_activity(activity(frames(1, c0=0.9), start_frame=100))

    assert after_both == []
    assert [(e.event_id, e.speaker) for e in over_the_second] == [(1, "speaker_0")]


def test_a_revision_starting_past_the_frames_held_is_an_error():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(1, c0=0.9)))

    with pytest.raises(ValueError, match="frame 500"):
        merger.add_activity(activity(frames(1, c0=0.9), start_frame=500))


@pytest.mark.parametrize("cap", [9, 0, -1])
def test_a_start_asking_for_a_cap_outside_one_to_the_limit_is_refused_with_4400(
    build_app, auth_headers, cap
):
    app = build_app(FakeAsrBackend(words("hello")), FakeDiarizerBackend(speaker_zero_activity(1)))
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream", headers=auth_headers) as ws,
    ):
        ws.send_json({**START, "max_speakers": cap})
        first = receive_event(ws)
        if isinstance(first, StartedEvent):  # not refused: end it rather than wait
            ws.send_json({"type": "cancel"})
        events, code = collect(ws)

    assert isinstance(first, ErrorEvent) or any(isinstance(e, ErrorEvent) for e in events)
    assert code == CloseCode.bad_start


def test_a_final_is_held_until_the_diarizer_has_covered_its_interval():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(8.5, c0=0.9)))

    held = merger.submit(0, "late", 8.0, 9.0)
    released = merger.add_activity(activity(frames(0.7, c0=0.9)))  # up to 9.2 s

    assert held == []
    assert [(e.id, e.speaker) for e in finals(released)] == [(0, "speaker_0")]


def test_flush_releases_a_final_the_diarizer_never_covered():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(1, c0=0.9)))
    merger.submit(0, "tail", 0.5, 2.0)

    assert [e.id for e in finals(merger.flush())] == [0]


def test_revised_activity_makes_a_relabel_naming_the_final():
    merger = Merger(max_speakers=8)
    released = merger.add_activity(
        activity(frames(1, c0=0.9), frames(1, c0=0.4, c1=0.6))  # 1.0–2.0 s: column 1
    )
    released += merger.submit(0, "one", 0.0, 1.0)
    released += merger.submit(1, "two", 1.0, 2.0)
    assert [e.speaker for e in finals(released)] == ["speaker_0", "speaker_1"]

    # The diarizer now hears column 0 over 1.0–2.0 s.
    revised = merger.add_activity(activity(frames(1, c0=0.9), start_frame=100))

    assert [(e.event_id, e.speaker) for e in revised if isinstance(e, RelabelEvent)] == [
        (1, "speaker_0")
    ]
    assert finals(revised) == []


def test_activity_that_changes_nothing_sends_no_relabel():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(1, c0=0.9)))
    merger.submit(0, "one", 0.0, 1.0)

    assert merger.add_activity(activity(frames(1, c0=0.8), start_frame=0)) == []


def test_rows_appended_after_a_shorter_revision_relabel_the_finals_they_land_under():
    merger = Merger(max_speakers=8)
    merger.add_activity(activity(frames(2, c0=0.9)))
    merger.submit(0, "one", 0.0, 1.0)
    merger.submit(1, "two", 1.0, 2.0)

    merger.add_activity(activity(frames(0.2, c0=0.9), start_frame=100))  # rows shortened to 120
    appended = merger.add_activity(activity(frames(0.8, c1=0.9)))

    assert appended == [RelabelEvent(event_id=1, speaker="speaker_1")]


def test_a_final_over_silence_before_anyone_speaks_claims_no_column():
    merger = Merger(max_speakers=1)
    merger.add_activity(activity(frames(1)))  # all-zero rows
    released = merger.submit(0, "quiet", 0.0, 1.0)
    released += merger.add_activity(activity(frames(1, c3=0.9)))
    released += merger.submit(1, "heard", 1.0, 2.0)

    assert [e.speaker for e in finals(released)] == ["speaker_0", "speaker_0"]
    assert merger.speakers == 1

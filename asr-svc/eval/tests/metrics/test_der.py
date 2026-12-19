"""DER against hand-written annotations.

`pyannote.metrics` drops the collar's width from the reference speech it divides by, so the
annotations below are sized to leave exactly 10 s of evaluated speech where a share is asserted.
"""

import pytest
from ai_tools_shared.models.asr import (
    FinalEvent,
    RelabelEvent,
    TranscriptSegment,
    VerboseTranscriptionResponse,
)
from eval.clients.stream import StreamResult, TimedEvent
from eval.metrics.buckets import Bucket
from eval.metrics.der import (
    DerClip,
    Turn,
    compute_der,
    speakers_in_segments,
    turns_from_segments,
    turns_from_stream,
)

SPEAKER_BUCKETS = [
    Bucket(name="2", min_value=2, max_value=3),
    Bucket(name="3", min_value=3, max_value=4),
    Bucket(name="5+", min_value=5),
]
LENGTH_BUCKETS = [
    Bucket(name="under 1 min", min_value=0, max_value=60),
    Bucket(name="over 5 min", min_value=300),
]


def _der(
    reference: list[Turn],
    hypothesis: list[Turn],
    *,
    first_emitted: list[Turn] | None = None,
    n_speakers: int = 2,
    duration_s: float = 30.0,
):
    clip = DerClip(
        reference=reference,
        hypothesis=hypothesis,
        first_emitted=first_emitted,
        duration_s=duration_s,
        n_speakers=n_speakers,
    )
    return compute_der([clip], SPEAKER_BUCKETS, LENGTH_BUCKETS)


def test_a_hypothesis_with_the_labels_swapped_scores_zero():
    reference = [Turn(start=0, end=5, speaker="A"), Turn(start=5, end=10, speaker="B")]
    hypothesis = [
        Turn(start=0, end=5, speaker="speaker_1"),
        Turn(start=5, end=10, speaker="speaker_0"),
    ]

    report = _der(reference, hypothesis)

    assert report.overall.der == pytest.approx(0)
    assert report.overall.confusion == pytest.approx(0)


def test_confusion_miss_and_false_alarm_are_separated():
    # Evaluated reference speech: A [0.25, 5.75] and B [8.25, 12.75], 10 s in all.
    reference = [Turn(start=0, end=6, speaker="A"), Turn(start=8, end=13, speaker="B")]
    hypothesis = [
        Turn(start=0, end=6, speaker="x"),
        Turn(start=6.5, end=7.5, speaker="x"),  # 1 s of silence: false alarm
        Turn(start=8, end=10.25, speaker="x"),  # 2 s of B given to A's speaker: confusion
        Turn(start=10.25, end=11.75, speaker="y"),  # B right; the last 1 s of B is missed
    ]

    cell = _der(reference, hypothesis).overall

    assert cell.confusion == pytest.approx(0.2)
    assert cell.missed == pytest.approx(0.1)
    assert cell.false_alarm == pytest.approx(0.1)
    assert cell.der == pytest.approx(0.4)
    assert cell.reference_s == pytest.approx(10)


def _turn_change(late_by: float):
    reference = [Turn(start=0, end=10, speaker="A"), Turn(start=10, end=20, speaker="B")]
    hypothesis = [
        Turn(start=0, end=10 + late_by, speaker="x"),
        Turn(start=10 + late_by, end=20, speaker="y"),
    ]
    return _der(reference, hypothesis)


def test_a_turn_change_inside_the_collar_adds_no_error_and_outside_it_does():
    assert _turn_change(0.2).overall.der == pytest.approx(0)
    assert _turn_change(0.4).overall.der > 0


def test_the_report_states_the_collar_and_that_overlap_is_scored():
    report = _turn_change(0.0)

    assert report.collar_each_side_s == 0.25
    assert report.overlap_scored is True


def _final(i: int, start: float, end: float, speaker: str) -> TimedEvent:
    event = FinalEvent(id=i, text="words", start=start, end=end, speaker=speaker)
    return TimedEvent(event=event, arrival_s=end, audio_s=end)


def test_relabels_are_applied_for_the_settled_hypothesis_and_ignored_for_the_first_emitted():
    relabel = RelabelEvent(event_id=1, speaker="speaker_1")
    stream = StreamResult(
        events=[
            _final(0, 0, 5, "speaker_0"),
            _final(1, 5, 10, "speaker_0"),
            TimedEvent(event=relabel, arrival_s=11, audio_s=11),
        ]
    )

    settled = turns_from_stream(stream, apply_relabels=True)
    first = turns_from_stream(stream, apply_relabels=False)

    assert [t.speaker for t in settled] == ["speaker_0", "speaker_1"]
    assert [t.speaker for t in first] == ["speaker_0", "speaker_0"]
    assert [(t.start, t.end) for t in settled] == [(0, 5), (5, 10)]

    reference = [Turn(start=0, end=5, speaker="A"), Turn(start=5, end=10, speaker="B")]
    report = _der(reference, settled, first_emitted=first)
    assert report.overall.der == pytest.approx(0)
    assert report.first_emitted is not None
    assert report.first_emitted.der == pytest.approx(0.5)


def test_the_file_routes_segments_are_the_hypothesis():
    response = VerboseTranscriptionResponse(
        text="one two",
        duration=10,
        segments=[
            TranscriptSegment(start=0, end=4, text="one", speaker="speaker_0"),
            TranscriptSegment(start=4, end=10, text="two", speaker="speaker_1"),
        ],
    )

    assert turns_from_segments(response) == [
        Turn(start=0, end=4, speaker="speaker_0"),
        Turn(start=4, end=10, speaker="speaker_1"),
    ]


def test_results_group_by_true_speaker_count_and_by_conversation_length():
    reference = [Turn(start=0, end=5, speaker="A"), Turn(start=5, end=10, speaker="B")]
    exact = DerClip(
        reference=reference,
        hypothesis=reference,
        duration_s=30,
        n_speakers=2,
    )
    half_missed = DerClip(
        reference=reference,
        hypothesis=[Turn(start=0, end=5, speaker="x")],
        duration_s=400,
        n_speakers=3,
    )

    report = compute_der([exact, half_missed], SPEAKER_BUCKETS, LENGTH_BUCKETS)

    assert report.by_speaker_count["2"].der == pytest.approx(0)
    assert report.by_speaker_count["3"].der == pytest.approx(0.5)
    assert report.by_length["under 1 min"].clips == 1
    assert report.by_length["over 5 min"].der == pytest.approx(0.5)
    assert "5+" not in report.by_speaker_count
    assert report.overall.clips == 2


def test_the_file_routes_speakers_found_are_the_distinct_segment_labels():
    response = VerboseTranscriptionResponse(
        text="one two three",
        duration=9,
        segments=[
            TranscriptSegment(start=0, end=3, text="one", speaker="speaker_0"),
            TranscriptSegment(start=3, end=6, text="two", speaker="speaker_1"),
            TranscriptSegment(start=6, end=9, text="three", speaker="speaker_0"),
        ],
    )

    assert speakers_in_segments(response) == 2

"""Streaming against the file route: the WER difference and the clips where streaming loses."""

import pytest
from eval.metrics.compare import ClipPair, compare_routes
from eval.metrics.der import Turn

TEN_WORDS = "one two three four five six seven eight nine ten"
ONE_DROPPED = "one two three four five six seven eight nine"


def test_streaming_dropping_one_word_of_ten_is_ten_points_above_the_file_route():
    pair = ClipPair(reference_text=TEN_WORDS, streaming_text=ONE_DROPPED, file_text=TEN_WORDS)

    comparison = compare_routes([pair])

    assert comparison.clips == 1
    assert comparison.mean_wer_difference == pytest.approx(0.1)
    assert comparison.streaming_worse == 1


def test_only_clips_where_streaming_is_worse_are_counted():
    worse = ClipPair(reference_text=TEN_WORDS, streaming_text=ONE_DROPPED, file_text=TEN_WORDS)
    same = ClipPair(reference_text=TEN_WORDS, streaming_text=TEN_WORDS, file_text=TEN_WORDS)
    better = ClipPair(reference_text=TEN_WORDS, streaming_text=TEN_WORDS, file_text=ONE_DROPPED)

    comparison = compare_routes([worse, same, better])

    assert comparison.clips == 3
    assert comparison.streaming_worse == 1
    assert comparison.mean_wer_difference == pytest.approx(0.0)


def test_streaming_giving_two_seconds_to_the_wrong_speaker_is_a_der_difference_of_0_2():
    # Evaluated reference speech after the collar: A [0.25, 5.75] and B [8.25, 12.75], 10 s.
    reference = [Turn(start=0, end=6, speaker="A"), Turn(start=8, end=13, speaker="B")]
    streaming = [
        Turn(start=0, end=6, speaker="s0"),
        Turn(start=8, end=10.25, speaker="s0"),  # 2 s of B given to A's speaker
        Turn(start=10.25, end=13, speaker="s1"),
    ]
    pair = ClipPair(
        reference_text=TEN_WORDS,
        streaming_text=TEN_WORDS,
        file_text=TEN_WORDS,
        reference_turns=reference,
        streaming_turns=streaming,
        file_turns=reference,
        duration_s=14,
    )

    comparison = compare_routes([pair])

    assert comparison.mean_der_difference == pytest.approx(0.2)
    assert comparison.der_streaming_worse == 1


def test_streaming_finding_one_speaker_too_many_is_a_speakers_difference_of_one():
    pair = ClipPair(
        reference_text=TEN_WORDS,
        streaming_text=TEN_WORDS,
        file_text=TEN_WORDS,
        true_speakers=2,
        streaming_speakers=3,
        file_speakers=2,
    )

    comparison = compare_routes([pair])

    assert comparison.mean_speakers_error_difference == pytest.approx(1)
    assert comparison.speakers_streaming_worse == 1


def test_a_clip_without_diarization_inputs_is_left_out_of_those_measures():
    pair = ClipPair(reference_text=TEN_WORDS, streaming_text=TEN_WORDS, file_text=TEN_WORDS)

    comparison = compare_routes([pair])

    assert comparison.mean_der_difference is None
    assert comparison.mean_speakers_error_difference is None
    assert comparison.der_streaming_worse == comparison.speakers_streaming_worse == 0

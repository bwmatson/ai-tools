"""WER by set and duration bucket, against ratios worked out by hand."""

import pytest
from eval.metrics.buckets import Bucket
from eval.metrics.wer import WerClip, compute_wer

BUCKETS = [
    Bucket(name="under 10 s", min_value=0, max_value=10),
    Bucket(name="10-30 s", min_value=10, max_value=30),
    Bucket(name="over 30 s", min_value=30),
]


def test_wer_by_set_and_by_bucket_equals_the_hand_computed_ratios():
    clips = [
        # one substitution in six words
        WerClip(
            reference="the cat sat on the mat", hypothesis="the cat sat on a mat", duration_s=5
        ),
        # one deletion in four words
        WerClip(reference="a b c d", hypothesis="a b c", duration_s=45),
    ]

    report = compute_wer(clips, BUCKETS)

    assert report.overall is not None
    assert report.overall.wer == pytest.approx(2 / 10)
    assert (report.overall.errors, report.overall.words, report.overall.clips) == (2, 10, 2)
    assert report.by_bucket["under 10 s"].wer == pytest.approx(1 / 6)
    assert report.by_bucket["under 10 s"].words == 6
    assert report.by_bucket["over 30 s"].wer == pytest.approx(1 / 4)
    assert report.by_bucket["over 30 s"].clips == 1
    assert "10-30 s" not in report.by_bucket


def test_the_normalizer_is_named_and_versioned():
    clips = [WerClip(reference="hello", hypothesis="hello", duration_s=1)]

    report = compute_wer(clips, BUCKETS)

    assert report.normalizer_name
    assert report.normalizer_version


def test_case_and_punctuation_are_normalized_away_but_apostrophes_are_kept():
    clips = [
        WerClip(reference="Don't stop, please.", hypothesis="don't STOP please", duration_s=1),
        WerClip(reference="Don't stop", hypothesis="dont stop", duration_s=1),
    ]

    report = compute_wer(clips, BUCKETS)

    assert report.overall is not None
    assert (report.overall.errors, report.overall.words) == (1, 5)


def test_a_set_without_a_transcript_has_no_wer():
    clips = [WerClip(reference=None, hypothesis="some words", duration_s=1)]

    report = compute_wer(clips, BUCKETS)

    assert report.overall is None
    assert report.by_bucket == {}

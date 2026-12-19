"""Speakers found, label stability, final latency, real-time factor and the streaming tail."""

import pytest
from ai_tools_shared.models.asr import (
    DoneEvent,
    FinalEvent,
    RelabelEvent,
    VerboseTranscriptionResponse,
)
from eval.clients.file import FileResult
from eval.clients.stream import FRAME_S, Failure, StreamResult, TimedEvent
from eval.metrics.speakers import speakers_found
from eval.metrics.stability import stability
from eval.metrics.timing import final_latency, real_time_factor, streaming_tail


def _final(i: int, end: float, *, arrival: float | None = None, audio: float = 0.0) -> TimedEvent:
    event = FinalEvent(id=i, text="words", start=end - 1.0, end=end, speaker="speaker_0")
    return TimedEvent(event=event, arrival_s=arrival if arrival is not None else end, audio_s=audio)


def _relabel(event_id: int, *, audio: float) -> TimedEvent:
    event = RelabelEvent(event_id=event_id, speaker="speaker_1")
    return TimedEvent(event=event, arrival_s=audio, audio_s=audio)


def test_speakers_found_is_a_table_of_true_by_found_with_its_mean_absolute_error():
    found = speakers_found([(2, 2), (2, 3), (3, 3)])

    assert found.table[2][2] == 1
    assert found.table[2][3] == 1
    assert found.table[3][3] == 1
    assert found.mean_absolute_error == pytest.approx(1 / 3)


def test_a_relabel_is_counted_once_with_its_lateness_in_audio_seconds():
    result = StreamResult(
        events=[
            _final(0, 4.0, audio=4.0),
            _final(1, 8.0, audio=8.0),
            # the relabel of final 0 arrives when 7.5 s of audio had been sent
            _relabel(0, audio=7.5),
        ]
    )

    found = stability([result])

    assert found.relabels_per_clip == [1]
    assert found.share_relabelled == pytest.approx(0.5)
    assert found.lateness_s is not None
    assert found.lateness_s.median == pytest.approx(3.5)
    assert found.lateness_s.p95 == pytest.approx(3.5)
    assert found.lateness_s.maximum == pytest.approx(3.5)


def test_a_stream_without_relabels_has_none_relabelled_and_no_lateness():
    result = StreamResult(events=[_final(0, 4.0), _final(1, 8.0)])

    found = stability([result])

    assert found.relabels_per_clip == [0]
    assert found.share_relabelled == 0
    assert found.lateness_s is None


def _paced_stream(*, pace: float = 1.0) -> StreamResult:
    """21 finals; final j ends at second j + 0.95 and arrives j * 0.1 s after its audio was sent."""
    frame_times = [i * FRAME_S for i in range(210)]
    finals = []
    for j in range(21):
        end = (j + 1) - 0.05
        sent = frame_times[10 * (j + 1) - 1]  # the frame holding audio second `end`
        finals.append(_final(j, end, arrival=sent + 0.1 * j))
    return StreamResult(events=finals, frame_times_s=frame_times, pace=pace)


def test_final_latency_has_the_hand_computed_median_and_95th_percentile():
    summary = final_latency([_paced_stream()])

    assert summary is not None
    assert summary.median_s == pytest.approx(1.0)
    assert summary.p95_s == pytest.approx(1.9)
    assert summary.finals == 21
    assert summary.comparable is True


def test_final_latency_is_marked_not_comparable_off_pace_one():
    summary = final_latency([_paced_stream(), _paced_stream(pace=4.0)])

    assert summary is not None
    assert summary.comparable is False


def test_the_streaming_tail_is_done_minus_end():
    done = DoneEvent(duration_s=21.0, speakers=2)
    result = StreamResult(
        events=[TimedEvent(event=done, arrival_s=21.4, audio_s=21.0)], end_sent_s=21.0
    )

    assert streaming_tail(result) == pytest.approx(0.4)


def test_a_stream_that_never_finished_has_no_tail():
    result = StreamResult(events=[], end_sent_s=21.0, failure=Failure(code=1011, message="lost"))

    assert streaming_tail(result) is None


def test_the_file_routes_real_time_factor_is_the_request_time_over_the_audio():
    response = VerboseTranscriptionResponse(text="words", duration=12.0, segments=[])

    assert real_time_factor(FileResult(response=response, elapsed_s=6.0)) == pytest.approx(0.5)


def test_a_failed_file_request_has_no_real_time_factor():
    failed = FileResult(
        response=None, elapsed_s=0.2, failure=Failure(code=413, message="too large")
    )

    assert real_time_factor(failed) is None

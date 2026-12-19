"""The streaming client against a fake service: protocol, parsing, timing, failures, pace."""

import asyncio

from ai_tools_shared.models.asr import (
    DoneEvent,
    ErrorEvent,
    FinalEvent,
    RelabelEvent,
    StartedEvent,
)
from eval.clients.stream import FRAME_BYTES, FRAME_S, SAMPLE_RATE, StreamResult, stream_clip
from fakes.fake_service import FakeService, ScriptedEvent, serve
from fakes.probe_service import SERVICE_KEY
from fakes.stepping_clock import FakeClock
from fakes.synthetic_audio import tone_pcm

CLIP_S = 3.0
FRAMES = 30


def _stream(service: FakeService, *, pace: float = 1.0) -> tuple[StreamResult, FakeClock]:
    clock = FakeClock()
    result = asyncio.run(
        stream_clip(
            service.url,
            SERVICE_KEY,
            tone_pcm(CLIP_S),
            pace=pace,
            clock=clock,
            sleep=clock.sleep,
        )
    )
    return result, clock


def test_sends_start_then_pcm_frames_then_end_with_the_key():
    with serve(FakeService()) as service:
        _stream(service)

    assert service.received == ["start", *["frame"] * FRAMES, "end"]
    assert service.starts[0].sample_rate == SAMPLE_RATE
    assert service.starts[0].latency_ms == 560
    assert set(service.frame_sizes) == {FRAME_BYTES}
    assert service.stream_keys == [SERVICE_KEY]


def test_parses_every_event_with_the_wire_models_and_times_it():
    final = FinalEvent(id=0, text="hello", start=0.0, end=1.0, speaker="speaker_0")
    relabel = RelabelEvent(event_id=0, speaker="speaker_1")
    script = [
        ScriptedEvent(event=final, after_frames=10),
        ScriptedEvent(event=relabel, after_frames=20),
    ]
    with serve(FakeService(script=script)) as service:
        result, _ = _stream(service)

    assert [type(t.event) for t in result.events] == [
        StartedEvent,
        FinalEvent,
        RelabelEvent,
        DoneEvent,
    ]
    assert result.events[1].event == final
    assert result.events[2].event == relabel
    assert result.failure is None
    assert len(result.frame_times_s) == FRAMES
    # The service answered after frame 10: at least that much audio had been sent by then.
    assert 10 * FRAME_S - 1e-9 <= result.events[1].audio_s <= CLIP_S + 1e-9
    assert result.events[1].arrival_s >= result.frame_times_s[9]
    arrivals = [t.arrival_s for t in result.events]
    audio_clock = [t.audio_s for t in result.events]
    assert arrivals == sorted(arrivals)
    assert audio_clock == sorted(audio_clock)
    assert result.end_sent_s is not None
    assert result.end_sent_s >= result.frame_times_s[-1]
    assert result.events[-1].arrival_s >= result.end_sent_s


def test_an_error_event_and_a_bad_close_code_make_a_failed_measurement():
    script = [ScriptedEvent(event=ErrorEvent(message="model exploded"), after_frames=5)]
    service = FakeService(script=script, close_after_frames=5, close_code=1011)
    with serve(service):
        result, _ = _stream(service)

    assert result.failure is not None
    assert result.failure.code == 1011
    assert "model exploded" in result.failure.message
    assert [type(t.event) for t in result.events] == [StartedEvent, ErrorEvent]


def test_a_close_before_started_is_a_failed_measurement_with_the_code():
    with serve(FakeService(close_on_connect=4429)) as service:
        result, _ = _stream(service)

    assert result.failure is not None
    assert result.failure.code == 4429
    assert result.events == []


def test_real_time_pace_spreads_the_frames_over_the_clip_and_four_times_pace_does_not():
    with serve(FakeService()) as service:
        real_time, _ = _stream(service, pace=1.0)
        fast, _ = _stream(service, pace=4.0)

    assert real_time.pace == 1.0
    assert fast.pace == 4.0
    assert real_time.frame_times_s[-1] - real_time.frame_times_s[0] >= 2.8
    assert fast.frame_times_s[-1] - fast.frame_times_s[0] <= 1.0


def test_a_wrong_key_is_a_refused_handshake_with_the_status_and_no_events():
    with serve(FakeService()) as service:
        result = asyncio.run(stream_clip(service.url, "not-the-key", tone_pcm(CLIP_S)))

    assert result.failure is not None
    assert result.failure.code == 403
    assert result.events == []


def test_a_stream_that_never_sends_done_times_out_as_a_failed_measurement():
    clock = FakeClock()
    with serve(FakeService(hold_done=True)) as service:
        result = asyncio.run(
            stream_clip(
                service.url,
                SERVICE_KEY,
                tone_pcm(CLIP_S),
                clock=clock,
                sleep=clock.sleep,
                pace=60.0,  # so the budget is 0.1 s of real time
                tail_timeout_s=0.05,
            )
        )

    assert result.failure is not None
    assert result.failure.code is None
    assert "timed out" in result.failure.message

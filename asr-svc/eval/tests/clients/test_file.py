"""The file client against a fake service: `verbose_json` with the key, and the refusals."""

from ai_tools_shared.models.asr import TranscriptSegment, VerboseTranscriptionResponse
from eval.clients.file import transcribe_file
from fakes.fake_service import (
    PCM_BYTES_PER_SECOND,
    WAV_HEADER_BYTES,
    FakeService,
    serve,
)
from fakes.probe_service import SERVICE_KEY
from fakes.stepping_clock import FakeClock
from fakes.synthetic_audio import tone_pcm

CLIP_S = 2.0


def test_posts_verbose_json_with_the_key_and_parses_the_reply():
    reply = VerboseTranscriptionResponse(
        text="good morning everyone",
        duration=CLIP_S,
        segments=[
            TranscriptSegment(start=0.0, end=1.0, text="good morning", speaker="speaker_0"),
            TranscriptSegment(start=1.0, end=2.0, text="everyone", speaker="speaker_1"),
        ],
    )
    pcm = tone_pcm(CLIP_S)
    with serve(FakeService(file_response=reply)) as service:
        result = transcribe_file(service.url, SERVICE_KEY, pcm)

    (request,) = service.file_requests
    assert request.api_key == SERVICE_KEY
    assert request.response_format == "verbose_json"
    assert request.model
    assert request.upload_starts_with == b"RIFF"
    assert request.upload_bytes == WAV_HEADER_BYTES + len(pcm)
    assert result.failure is None
    assert result.response == reply


def test_the_elapsed_time_is_read_from_the_injected_clock():
    clock = FakeClock()
    with serve(FakeService()) as service:
        result = transcribe_file(service.url, SERVICE_KEY, tone_pcm(CLIP_S), clock=clock)

    assert result.elapsed_s == 0.0
    assert result.response is not None
    assert result.response.duration == len(tone_pcm(CLIP_S)) / PCM_BYTES_PER_SECOND


def test_a_rejected_key_is_a_failed_measurement_with_the_status():
    with serve(FakeService()) as service:
        result = transcribe_file(service.url, "not-the-key", tone_pcm(CLIP_S))

    assert result.response is None
    assert result.failure is not None
    assert result.failure.code == 401


def test_a_too_large_upload_is_a_failed_measurement_with_the_status():
    with serve(FakeService(file_status=413)) as service:
        result = transcribe_file(service.url, SERVICE_KEY, tone_pcm(CLIP_S))

    assert result.response is None
    assert result.failure is not None
    assert result.failure.code == 413

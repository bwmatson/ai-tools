"""No transcript text in a log record or a span (asr-streaming-service task 7.5).

A distinctive word is the fake ASR's text. The service must still log and
trace what it does, so each test also requires some records and spans: a
service that logs nothing would otherwise pass."""

import logging

import pytest
from fakes.audio_files import write_wav
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import START, collect, speaker_activity, speech, words
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

SECRET = "zanzibarquokka"


@pytest.fixture
def spans(monkeypatch) -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(trace, "_TRACER_PROVIDER", provider)
    return exporter


def _span_text(span: ReadableSpan) -> str:
    return repr(
        (
            span.name,
            dict(span.attributes or {}),
            [(e.name, dict(e.attributes or {})) for e in span.events],
            span.status.description,
        )
    )


def _backends() -> tuple[FakeAsrBackend, FakeDiarizerBackend]:
    return FakeAsrBackend(words(SECRET, "hello")), FakeDiarizerBackend(speaker_activity(2))


def _assert_nothing_said(caplog, spans: InMemorySpanExporter) -> None:
    ours = [r for r in caplog.records if r.name.split(".")[0] == "src"]
    finished = spans.get_finished_spans()
    assert ours, "the service logged nothing"
    assert finished, "the service recorded no span"
    for record in ours:
        assert SECRET not in record.getMessage() + repr(vars(record))
    for span in finished:
        assert SECRET not in _span_text(span)


def test_a_streaming_session_logs_and_traces_no_transcript_text(
    build_app, auth_headers, caplog, spans
):
    caplog.set_level(logging.DEBUG)
    asr, diarizer = _backends()
    with TestClient(build_app(asr, diarizer)) as client:
        with client.websocket_connect("/v1/stream", headers=auth_headers) as ws:
            ws.send_json(START)
            ws.send_bytes(speech())
            ws.send_bytes(speech())
            ws.send_json({"type": "end"})
            events, _ = collect(ws)

    assert any(SECRET in getattr(e, "text", "") for e in events)  # it reached the client
    _assert_nothing_said(caplog, spans)


def test_a_file_job_logs_and_traces_no_transcript_text(
    build_app, auth_headers, caplog, spans, tmp_path
):
    caplog.set_level(logging.DEBUG)
    asr, diarizer = _backends()
    wav = write_wav(tmp_path / "a.wav", 2)
    with TestClient(build_app(asr, diarizer)) as client:
        with wav.open("rb") as f:
            response = client.post(
                "/v1/audio/transcriptions",
                headers=auth_headers,
                files={"file": (wav.name, f, "audio/wav")},
                data={"model": "asr", "response_format": "verbose_json"},
            )

    assert SECRET in response.text  # it reached the client
    _assert_nothing_said(caplog, spans)

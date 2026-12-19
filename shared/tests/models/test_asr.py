"""The wire models of asr-svc (asr-streaming-service change, task 1.1): every
client message and server event round-trips through its model, an event of an
unknown type is refused, `final` requires a speaker and `partial` has none, and
the closed sets are the values the change's design lists."""

from enum import IntEnum, StrEnum

import pytest
from ai_tools_shared.models import asr
from pydantic import TypeAdapter, ValidationError

CLIENT_MESSAGES = [
    ("start", asr.StartMessage, {"sample_rate": 16000, "latency_ms": 300}),
    (
        "start",
        asr.StartMessage,
        {"sample_rate": 16000, "latency_ms": 560, "language": "en", "max_speakers": 3},
    ),
    ("end", asr.EndMessage, {}),
    ("cancel", asr.CancelMessage, {}),
    ("keepalive", asr.KeepaliveMessage, {}),
]

SERVER_EVENTS = [
    ("started", asr.StartedEvent, {"latency_ms": 560, "diarizer_mode": "low_latency"}),
    ("partial", asr.PartialEvent, {"text": "hello wor", "start": 0.0, "end": 0.56}),
    (
        "final",
        asr.FinalEvent,
        {"id": 1, "text": "hello world", "start": 0.0, "end": 1.12, "speaker": "speaker_0"},
    ),
    ("relabel", asr.RelabelEvent, {"event_id": 1, "speaker": "speaker_1"}),
    ("closing", asr.ClosingEvent, {"reason": "going_away"}),
    ("done", asr.DoneEvent, {"duration_s": 12.0, "speakers": 2}),
    ("session_expiring", asr.SessionExpiringEvent, {"expires_in_s": 30.0}),
    ("error", asr.ErrorEvent, {"message": "bad start"}),
]


def _ids(cases):
    return [f"{kind}-{i}" for i, (kind, _model, _fields) in enumerate(cases)]


@pytest.mark.parametrize(("kind", "model", "fields"), CLIENT_MESSAGES, ids=_ids(CLIENT_MESSAGES))
def test_client_message_round_trips_through_its_model(kind, model, fields):
    message = model(**fields)

    parsed = TypeAdapter(asr.ClientMessage).validate_json(message.model_dump_json())

    assert type(parsed) is model
    assert parsed == message
    assert parsed.type is asr.ClientMessageType[kind]


@pytest.mark.parametrize(("kind", "model", "fields"), SERVER_EVENTS, ids=_ids(SERVER_EVENTS))
def test_server_event_round_trips_through_its_model(kind, model, fields):
    event = model(**fields)

    parsed = TypeAdapter(asr.ServerEvent).validate_json(event.model_dump_json())

    assert type(parsed) is model
    assert parsed == event
    assert parsed.type is asr.EventType[kind]


def test_an_event_of_an_unknown_type_is_rejected():
    with pytest.raises(ValidationError):
        TypeAdapter(asr.ServerEvent).validate_python({"type": "transcript", "text": "hi"})


def test_a_client_message_of_an_unknown_type_is_rejected():
    with pytest.raises(ValidationError):
        TypeAdapter(asr.ClientMessage).validate_python({"type": "pause"})


def test_a_final_requires_a_speaker():
    with pytest.raises(ValidationError):
        asr.FinalEvent(id=1, text="hello", start=0.0, end=1.0)
    with pytest.raises(ValidationError):
        asr.FinalEvent(id=1, text="hello", start=0.0, end=1.0, speaker=None)


def test_a_partial_has_a_null_speaker():
    partial = asr.PartialEvent(text="hel", start=0.0, end=0.5)

    assert partial.model_dump(mode="json")["speaker"] is None
    with pytest.raises(ValidationError):
        asr.PartialEvent(text="hel", start=0.0, end=0.5, speaker="speaker_0")


def test_events_are_immutable():
    event = asr.FinalEvent(id=1, text="hi", start=0.0, end=1.0, speaker="speaker_0")

    with pytest.raises(ValidationError):
        event.text = "changed"


def test_the_close_codes_are_the_values_the_design_lists():
    assert issubclass(asr.CloseCode, IntEnum)
    assert {code.name: int(code) for code in asr.CloseCode} == {
        "normal": 1000,
        "going_away": 1001,
        "internal_error": 1011,
        "bad_start": 4400,
        "idle": 4408,
        "max_duration": 4413,
        "capacity": 4429,
    }


def test_the_closing_reasons_name_each_way_a_session_ends():
    assert issubclass(asr.ClosingReason, StrEnum)
    assert {reason.value for reason in asr.ClosingReason} == {
        "end",
        "idle",
        "no_speech",
        "max_duration",
        "going_away",
    }


def test_the_event_and_message_types_are_the_ones_the_design_lists():
    assert {t.value for t in asr.ClientMessageType} == {"start", "end", "cancel", "keepalive"}
    assert {t.value for t in asr.EventType} == {
        "started",
        "partial",
        "final",
        "relabel",
        "closing",
        "done",
        "session_expiring",
        "error",
    }


def test_the_response_formats_and_diarizer_modes_are_the_ones_the_design_lists():
    assert {f.value for f in asr.ResponseFormat} == {"json", "verbose_json", "text"}
    assert {m.value for m in asr.DiarizerMode} == {
        "low_latency",
        "very_low_latency",
        "ultra_low_latency",
        "offline",
    }


@pytest.mark.parametrize(
    "enum",
    [
        asr.ClientMessageType,
        asr.EventType,
        asr.ClosingReason,
        asr.ResponseFormat,
        asr.DiarizerMode,
    ],
)
def test_every_closed_set_is_a_str_enum(enum):
    assert issubclass(enum, StrEnum)
    assert len(enum) > 0


@pytest.mark.parametrize(
    ("model", "fields"),
    [(model, fields) for _kind, model, fields in CLIENT_MESSAGES],
    ids=_ids(CLIENT_MESSAGES),
)
def test_a_client_message_with_an_unknown_field_is_rejected(model, fields):
    with pytest.raises(ValidationError):
        model(**fields, max_speaker=3)


def test_the_model_list_round_trips_and_names_its_object():
    listing = asr.ModelList(data=[asr.ModelInfo(id="org/asr", revision="a" * 40)])

    assert listing.object == "list"
    assert asr.ModelList.model_validate_json(listing.model_dump_json()) == listing

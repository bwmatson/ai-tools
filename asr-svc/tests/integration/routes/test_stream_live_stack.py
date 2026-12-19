"""`/v1/stream` driven as a client would (asr-streaming-service tasks 10.1 to
10.3): a scripted WebSocket client against the dev stack's service, and, for the
idle close, against a service this process starts with a short idle timeout.

Run with `scripts/dev-stack.sh test`, which exports ASR_URL and ASR_API_KEY."""

import pytest
from ai_tools_shared.models.asr import (
    CancelMessage,
    CloseCode,
    ClosingEvent,
    ClosingReason,
    DoneEvent,
    FinalEvent,
    PartialEvent,
    StartedEvent,
)
from fakes.audio_files import TWO_SPEAKERS_CHANGE_S as SPEAKER_CHANGE_S
from fakes.live_stream_client import (
    describe,
    final_speakers,
    read_events,
    send_audio,
    send_message,
    start,
    stream_clip,
    ws_url,
)
from fakes.stream_client import SAMPLE_RATE
from websockets.asyncio.client import connect

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

# Seconds of silence put between the two speakers, over the service's 1 s pause.
GAP_S = 2


def _finals(events) -> list[FinalEvent]:
    return [event for event in events if isinstance(event, FinalEvent)]


def _text(events) -> str:
    return " ".join(event.text for event in _finals(events)).lower()


async def test_a_client_streams_the_single_speaker_clip_and_gets_its_words_then_done(
    stack, single_speaker_pcm
):
    async with connect(
        ws_url(stack.asr_url), additional_headers={"X-Api-Key": stack.asr_api_key}
    ) as ws:
        events = await stream_clip(ws, single_speaker_pcm)

    assert isinstance(events[0], StartedEvent)
    kinds = [type(event) for event in events]
    first_final = kinds.index(FinalEvent)
    assert PartialEvent in kinds[:first_final], "a partial must arrive before the first final"
    for word in ("managerial", "position"):
        assert word in _text(events)
    assert isinstance(events[-1], DoneEvent)
    assert events[-1].duration_s == pytest.approx(
        len(single_speaker_pcm) / (SAMPLE_RATE * 2), abs=1.0
    )
    assert ws.close_code == CloseCode.normal


# What this test leaves unasserted, seen in the live run of 2026-10-22: the
# service put a speaker change and a 2 s pause inside one final (so one label
# for it), and stamped a final past the end of the audio (9.72 s on 8.6 s). It
# asserts neither away and does not hide them: its failure message keeps the
# table of finals. They are for the evaluation change
# (`asr-service-is-evaluated-against-public-datasets`) to measure.
async def test_the_two_speaker_clip_gets_ordered_finals_with_the_second_speaker_labelled_apart(
    stack, two_speakers_pcm
):
    # The service finalizes an utterance only after a pause, and the clip's two
    # speakers follow each other with none: the test puts one between them.
    split = round(SPEAKER_CHANGE_S * SAMPLE_RATE) * 2
    gap = bytes(GAP_S * SAMPLE_RATE * 2)
    paused_pcm = two_speakers_pcm[:split] + gap + two_speakers_pcm[split:]
    async with connect(
        ws_url(stack.asr_url), additional_headers={"X-Api-Key": stack.asr_api_key}
    ) as ws:
        events = await stream_clip(ws, paused_pcm)

    labels = final_speakers(events)
    finals = _finals(events)
    shown = f"\n{describe(events)}\nclose code: {ws.close_code}"
    assert len(finals) >= 2, shown
    assert len({labels[f.id] for f in finals}) >= 2, shown
    second_speaker = [f for f in finals if "he knew that she" in f.text.lower()]
    assert second_speaker, shown
    assert labels[second_speaker[0].id] != labels[finals[0].id], shown
    assert [f.id for f in finals] == sorted(f.id for f in finals), shown
    assert isinstance(events[-1], DoneEvent), shown
    assert events[-1].speakers == 2, shown
    assert ws.close_code == CloseCode.normal, shown


async def test_a_client_that_goes_quiet_is_told_closing_gets_the_remaining_finals_then_4408(
    short_idle_service, api_key, single_speaker_pcm
):
    headers = {"X-Api-Key": api_key}
    async with connect(ws_url(short_idle_service), additional_headers=headers) as ws:
        await start(ws)
        await send_audio(ws, single_speaker_pcm)
        # Neither more audio nor `end`: the two-second idle timer is what ends this.
        events = await read_events(ws)

    kinds = [type(event) for event in events]
    closing = kinds.index(ClosingEvent)
    assert events[closing].reason == ClosingReason.idle
    assert isinstance(events[-1], DoneEvent)
    assert closing < len(events) - 1
    for word in ("managerial", "position"):
        assert word in _text(events)
    assert ws.close_code == CloseCode.idle


async def test_a_cancel_frees_the_only_slot_for_the_next_client(short_idle_service, api_key):
    headers = {"X-Api-Key": api_key}
    url = ws_url(short_idle_service)
    async with connect(url, additional_headers=headers) as first:
        assert isinstance(await start(first), StartedEvent)
        await send_message(first, CancelMessage())
        assert await read_events(first) == []
    assert first.close_code == CloseCode.normal

    async with connect(url, additional_headers=headers) as second:
        assert isinstance(await start(second), StartedEvent)
        await send_message(second, CancelMessage())
        await read_events(second)
    assert second.close_code == CloseCode.normal

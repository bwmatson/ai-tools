"""`POST /v1/audio/transcriptions` as a consumer calls it (asr-streaming-service
task 10.4): the two-speaker clip posted to the dev stack's service with the
service's own key.

Run with `scripts/dev-stack.sh test`, which exports ASR_URL and ASR_API_KEY."""

from pathlib import Path

import httpx
import pytest
from ai_tools_shared.models.asr import VerboseTranscriptionResponse
from fakes.audio_files import TWO_SPEAKERS_CHANGE_S as SPEAKER_CHANGE_S

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

_CLIP = Path(__file__).resolve().parents[2] / "fixtures" / "audio" / "two_speakers.flac"


async def test_the_two_speaker_clip_comes_back_as_segments_with_two_labels_in_order(stack):
    assert stack.asr_api_key != stack.litellm_master_key, "a consumer's key, never the master"
    async with httpx.AsyncClient(base_url=stack.asr_url, timeout=300) as client:
        response = await client.post(
            "/v1/audio/transcriptions",
            headers={"X-Api-Key": stack.asr_api_key},
            files={"file": (_CLIP.name, _CLIP.read_bytes(), "audio/flac")},
            data={"model": "asr", "response_format": "verbose_json"},
        )

    response.raise_for_status()
    result = VerboseTranscriptionResponse.model_validate(response.json())
    assert result.duration == pytest.approx(6.6, abs=0.5)
    text = result.text.lower()
    for word in ("managerial", "position", "hundred", "years"):
        assert word in text

    labels = [segment.speaker for segment in result.segments]
    assert len(set(labels)) == 2
    first = [s.speaker for s in result.segments if (s.start + s.end) / 2 < SPEAKER_CHANGE_S]
    second = [s.speaker for s in result.segments if (s.start + s.end) / 2 >= SPEAKER_CHANGE_S]
    assert len(set(first)) == 1
    assert len(set(second)) == 1
    assert first[0] != second[0]
    assert [s.start for s in result.segments] == sorted(s.start for s in result.segments)

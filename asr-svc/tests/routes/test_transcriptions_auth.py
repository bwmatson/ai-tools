"""The key gate on `/v1/audio/transcriptions` (asr-streaming-service task 7.3),
through the real app with the fake backends injected."""

import pytest
from fakes.audio_files import write_wav
from fakes.fake_backends import FakeAsrBackend, FakeDiarizerBackend
from fakes.stream_client import speaker_activity, words
from fastapi.testclient import TestClient

URL = "/v1/audio/transcriptions"


def _post(client, headers, wav):
    with wav.open("rb") as f:
        return client.post(
            URL,
            headers=headers,
            files={"file": (wav.name, f, "audio/wav")},
            data={"model": "asr", "response_format": "json"},
        )


@pytest.mark.parametrize("headers", [{}, {"X-Api-Key": "wrong"}], ids=["missing", "wrong"])
def test_a_missing_or_wrong_key_gives_401_and_starts_no_model_run(
    build_app, auth_headers, tmp_path, headers
):
    wav = write_wav(tmp_path / "a.wav", 2)
    asr = FakeAsrBackend(words("hello"))
    diarizer = FakeDiarizerBackend(speaker_activity(1))
    with TestClient(build_app(asr, diarizer)) as client:
        # The route exists and the right key is served, so the 401 below is
        # the key's and not a missing route's.
        assert _post(client, auth_headers, wav).status_code == 200
        opened = len(asr.streams)
        refused = _post(client, headers, wav)

    assert refused.status_code == 401
    assert len(asr.streams) == opened
    assert len(diarizer.diarized) == 1

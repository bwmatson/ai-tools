"""PCM framing and the audio clock (asr-streaming-service task 2.1)."""

import math
from array import array

import pytest
from src.audio.frames import SAMPLE_RATE, PcmFramer, UnsupportedSampleRate

CHUNK_MS = 80
CHUNK_SAMPLES = SAMPLE_RATE * CHUNK_MS // 1000
CHUNK_BYTES = CHUNK_SAMPLES * 2


def _pcm(samples: int, rate: int = SAMPLE_RATE) -> bytes:
    tone = (int(8000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(samples))
    return array("h", tone).tobytes()


def test_audio_is_cut_into_chunks_of_the_requested_length():
    framer = PcmFramer(CHUNK_MS)

    chunks = framer.feed(_pcm(CHUNK_SAMPLES * 3))

    assert [len(c) for c in chunks] == [CHUNK_BYTES] * 3


def test_the_remainder_is_held_for_the_next_call():
    framer = PcmFramer(CHUNK_MS)

    assert [len(c) for c in framer.feed(_pcm(CHUNK_SAMPLES + 100))] == [CHUNK_BYTES]
    chunks = framer.feed(_pcm(CHUNK_SAMPLES - 100))

    assert [len(c) for c in chunks] == [CHUNK_BYTES]
    assert framer.flush() == b""


def test_chunks_reassemble_to_the_input_across_uneven_feeds():
    pcm = _pcm(CHUNK_SAMPLES * 4 + 37)
    framer = PcmFramer(CHUNK_MS)

    out = []
    for start in range(0, len(pcm), 1001):  # odd size: splits mid-sample
        out.extend(framer.feed(pcm[start : start + 1001]))
    out.append(framer.flush())

    assert b"".join(out) == pcm


def test_flush_releases_the_short_remainder_once():
    framer = PcmFramer(CHUNK_MS)
    framer.feed(_pcm(CHUNK_SAMPLES + 50))

    assert len(framer.flush()) == 100
    assert framer.flush() == b""


def test_the_number_of_samples_fed_is_the_audio_clock():
    framer = PcmFramer(CHUNK_MS)
    assert framer.samples_fed == 0

    framer.feed(_pcm(CHUNK_SAMPLES + 50))
    assert framer.samples_fed == CHUNK_SAMPLES + 50

    framer.feed(_pcm(10))
    assert framer.samples_fed == CHUNK_SAMPLES + 60


@pytest.mark.parametrize("rate", [8_000, 44_100, 48_000])
def test_another_sample_rate_is_resampled_to_16_khz(rate):
    framer = PcmFramer(CHUNK_MS, sample_rate=rate)

    out = framer.feed(_pcm(rate, rate))  # one second
    out.append(framer.flush())

    total_samples = sum(len(c) for c in out) // 2
    assert abs(total_samples - SAMPLE_RATE) <= 32
    assert abs(framer.samples_fed - SAMPLE_RATE) <= 32
    assert all(len(c) == CHUNK_BYTES for c in out[:-1])


@pytest.mark.parametrize("rate", [0, 1])
def test_a_sample_rate_the_decoder_cannot_handle_is_refused(rate):
    with pytest.raises(UnsupportedSampleRate):
        PcmFramer(CHUNK_MS, sample_rate=rate)

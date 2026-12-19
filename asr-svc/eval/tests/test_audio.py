"""The tool's decode and resample to 16 kHz mono PCM16."""

import io

import numpy as np
import pytest
import soundfile
from eval.audio import decode_to_pcm16_16k, to_pcm16_16k


def _tone(seconds: float, rate: int) -> np.ndarray:
    t = np.arange(round(seconds * rate)) / rate
    return 0.3 * np.sin(2 * np.pi * 440 * t)


def test_a_stereo_float_tone_at_44100_hz_becomes_one_second_of_16k_mono():
    stereo = np.stack([_tone(1.0, 44100), _tone(1.0, 44100)], axis=1).astype(np.float32)

    pcm = to_pcm16_16k(stereo, 44100)

    assert len(pcm) == 16000 * 2


def test_16k_mono_int16_comes_back_byte_identical():
    samples = np.array([0, 1, -1, 32767, -32768, 1234], dtype=np.int16)

    assert to_pcm16_16k(samples, 16000) == samples.astype("<i2").tobytes()


def test_samples_beyond_full_scale_are_clipped():
    pcm = to_pcm16_16k(np.array([2.0, -2.0]), 16000)

    assert np.frombuffer(pcm, dtype="<i2").tolist() == [32767, -32768]


@pytest.mark.parametrize("fmt", ["WAV", "FLAC"])
def test_an_encoded_file_at_8k_decodes_to_16k_mono_pcm16(fmt):
    seconds = 0.5
    buffer = io.BytesIO()
    soundfile.write(buffer, _tone(seconds, 8000), 8000, format=fmt, subtype="PCM_16")

    pcm = decode_to_pcm16_16k(buffer.getvalue())

    assert len(pcm) == int(2 * 16000 * seconds)

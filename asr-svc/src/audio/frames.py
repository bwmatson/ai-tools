"""Fixed-size PCM chunking at 16 kHz mono PCM16, with the audio clock."""

import numpy as np
import soxr

SAMPLE_RATE = 16_000
_MIN_INPUT_RATE = 8_000
_MAX_INPUT_RATE = 192_000
_BYTES_PER_SAMPLE = 2


def pcm_bytes(ms: int) -> int:
    """The size of `ms` of 16 kHz mono PCM16 audio."""
    return SAMPLE_RATE * ms // 1000 * _BYTES_PER_SAMPLE


def drain_chunks(delay_ms: int, chunk_ms: int) -> int:
    """How many silent chunks of `chunk_ms` to feed so a stream with a delay of
    `delay_ms` has emitted every word it held back, before `flush()`."""
    return -(-delay_ms // chunk_ms)


class UnsupportedSampleRate(ValueError):
    """The input sample rate cannot be brought to 16 kHz."""


class PcmFramer:
    """Cuts PCM16 mono audio at `sample_rate` into chunks of `chunk_ms` at
    16 kHz, holding the remainder for the next `feed` and releasing it at
    `flush`. `samples_fed` is the audio clock: 16 kHz samples fed so far. For
    resampled input it counts samples that have left the resampler, so it lags
    the audio received by the resampler's delay (a few ms) until `flush`."""

    def __init__(self, chunk_ms: int, sample_rate: int = SAMPLE_RATE) -> None:
        if not _MIN_INPUT_RATE <= sample_rate <= _MAX_INPUT_RATE:
            raise UnsupportedSampleRate(f"cannot resample {sample_rate} Hz audio")
        self._chunk_bytes = pcm_bytes(chunk_ms)
        self._resampler = (
            None
            if sample_rate == SAMPLE_RATE
            else soxr.ResampleStream(sample_rate, SAMPLE_RATE, 1, dtype="int16")
        )
        self._odd_byte = b""
        self._held = b""
        self._samples_fed = 0

    @property
    def samples_fed(self) -> int:
        return self._samples_fed

    def feed(self, pcm: bytes) -> list[bytes]:
        pcm = self._odd_byte + pcm
        usable = len(pcm) - len(pcm) % _BYTES_PER_SAMPLE
        self._odd_byte = pcm[usable:]
        self._held += self._to_16k(pcm[:usable], last=False)
        chunks = []
        while len(self._held) >= self._chunk_bytes:
            chunks.append(self._held[: self._chunk_bytes])
            self._held = self._held[self._chunk_bytes :]
        return chunks

    def flush(self) -> bytes:
        tail = self._held + self._to_16k(b"", last=True)
        self._held = b""
        self._odd_byte = b""
        return tail

    def _to_16k(self, pcm: bytes, *, last: bool) -> bytes:
        if self._resampler is not None:
            samples = np.frombuffer(pcm, dtype=np.int16)
            pcm = self._resampler.resample_chunk(samples, last=last).tobytes()
        self._samples_fed += len(pcm) // _BYTES_PER_SAMPLE
        return pcm

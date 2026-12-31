"""Stand-ins for the Nemotron classes in `transformers` (asr-streaming-service
group 6), written against the call signatures on the two model cards: the
processors' `set_num_lookahead_tokens` / `set_streaming_mode` / `__call__` /
`extract_speaker_dict`, the ASR model's `generate(input_features=<iterator>,
streamer=...)`, and the diarizer's `model(**inputs, speaker_cache=...)` that
returns `logits` (1, frames, 8) and the next `speaker_cache`. What the real
models do with audio is group 9's to check; these only record how they were
called and hand back scripted output. `install_*` patches the classes onto the
`transformers` module for one test and returns the recorder."""

from types import GeneratorType, SimpleNamespace

import pytest
import torch
import transformers

SAMPLE_RATE = 16_000
SPEAKER_COLUMNS = 8
_ACTIVE, _SILENT = 5.0, -5.0


class _Inputs(dict):
    """What a processor returns: a mapping that also has `.input_features`,
    `.attention_mask` and `.to(...)`."""

    def __init__(self, **fields) -> None:
        super().__init__(**fields)
        self.__dict__.update(fields)

    def to(self, *_args, **_kwargs) -> "_Inputs":
        return self


class _Tokenizer:
    def __init__(self, vocab: list[str]) -> None:
        self._vocab = vocab

    def decode(self, ids, **_kwargs) -> str:
        return "".join(self._vocab[i] for i in ids)


def _processor_stub() -> SimpleNamespace:
    return SimpleNamespace(sampling_rate=SAMPLE_RATE, hop_length=160, win_length=400, n_fft=512)


_SUBSAMPLING = 8
_SUPPORTED_LOOKAHEAD = (0, 1, 6, 13)


class FakeAsrRuntime:
    """What the fake ASR model and processor were asked to do."""

    def __init__(self, words: list[str]) -> None:
        self.words = words
        self.model_loads: list[tuple[str, str]] = []
        self.processor_loads: list[tuple[str, str]] = []
        self.lookahead_calls: list[int] = []
        # Mel frames of every chunk any `generate` received, in order.
        self.chunk_frames: list[int] = []


class _AsrProcessor:
    """`runtime` and `tokenizer` are set by `install_fake_asr`."""

    runtime: FakeAsrRuntime
    tokenizer: _Tokenizer
    feature_extractor = _processor_stub()
    supported_num_lookahead_tokens = _SUPPORTED_LOOKAHEAD

    def __init__(self) -> None:
        self.default_num_lookahead_tokens = 13

    @classmethod
    def from_pretrained(cls, repo_id: str, revision: str | None = None, **_kwargs):
        cls.runtime.processor_loads.append((repo_id, revision))
        return cls()

    def set_num_lookahead_tokens(self, num_lookahead_tokens: int) -> None:
        if num_lookahead_tokens not in self.supported_num_lookahead_tokens:
            raise ValueError(f"`num_lookahead_tokens={num_lookahead_tokens}` is not supported")
        self.runtime.lookahead_calls.append(num_lookahead_tokens)
        self.default_num_lookahead_tokens = num_lookahead_tokens

    @property
    def num_mel_frames_first_audio_chunk(self) -> int:
        return 1 + _SUBSAMPLING * self.default_num_lookahead_tokens

    @property
    def num_mel_frames_per_audio_chunk(self) -> int:
        return _SUBSAMPLING * (self.default_num_lookahead_tokens + 1)

    @property
    def num_samples_first_audio_chunk(self) -> int:
        fe = self.feature_extractor
        return (self.num_mel_frames_first_audio_chunk - 1) * fe.hop_length + fe.win_length // 2

    @property
    def num_samples_per_audio_chunk(self) -> int:
        fe = self.feature_extractor
        return self.num_mel_frames_per_audio_chunk * fe.hop_length + fe.win_length

    def __call__(
        self, audio, sampling_rate=None, is_streaming=False, is_first_audio_chunk=True, **_kw
    ) -> _Inputs:
        fe = self.feature_extractor
        if sampling_rate != fe.sampling_rate:
            raise ValueError("the sampling rate does not match the processor's")
        if not is_streaming and not is_first_audio_chunk:
            raise ValueError("`is_first_audio_chunk` must be `True` when not streaming")
        # The frames the extractor yields for this much audio: the centred
        # first chunk and the uncentred later ones are what the
        # `num_samples_*` properties are sized for.
        if is_first_audio_chunk:
            frames = len(audio) // fe.hop_length
        else:
            frames = (len(audio) - fe.win_length) // fe.hop_length
        return _Inputs(
            input_features=torch.zeros(1, frames, 128),
            num_lookahead_tokens=self.default_num_lookahead_tokens,
        )


class _AsrModel:
    """`runtime` is set by `install_fake_asr`."""

    runtime: FakeAsrRuntime
    device = "cpu"
    dtype = torch.float32
    config = SimpleNamespace(
        encoder_config=SimpleNamespace(subsampling_factor=_SUBSAMPLING),
    )

    @classmethod
    def from_pretrained(cls, repo_id: str, revision: str | None = None, **_kwargs):
        cls.runtime.model_loads.append((repo_id, revision))
        return cls()

    def to(self, *_args, **_kwargs):
        return self

    def eval(self):
        return self

    def _validate_stream_chunk(self, chunk, is_first_chunk: bool) -> None:
        right = self._streaming_num_lookahead_tokens
        required = 1 + _SUBSAMPLING * right if is_first_chunk else _SUBSAMPLING * (right + 1)
        self.runtime.chunk_frames.append(chunk.shape[1])
        if chunk.shape[1] != required:
            raise ValueError(
                f"Streaming chunk has {chunk.shape[1]} mel frames but "
                f"num_lookahead_tokens={right} requires exactly {required}"
            )

    def generate(self, inputs=None, **kwargs) -> None:
        input_features = kwargs.get("input_features", inputs)
        self._streaming = isinstance(input_features, GeneratorType)
        if not self._streaming:
            raise ValueError("the fake only streams")
        num_lookahead_tokens = kwargs.pop("num_lookahead_tokens", None)
        if num_lookahead_tokens is None:
            raise ValueError("Streaming `generate` requires `num_lookahead_tokens`")
        self._streaming_num_lookahead_tokens = num_lookahead_tokens
        try:
            self._emit(input_features, kwargs["streamer"])
        finally:
            for attr in ("_streaming", "_streaming_num_lookahead_tokens"):
                if hasattr(self, attr):
                    delattr(self, attr)

    def _emit(self, chunks, streamer) -> None:
        """Each word one input chunk late, the last when the chunks end."""
        held: int | None = None
        upcoming = iter(range(len(self.runtime.words)))
        for k, chunk in enumerate(chunks):
            self._validate_stream_chunk(chunk, is_first_chunk=k == 0)
            if held is not None:
                streamer.put(torch.tensor([[held]]))
            held = next(upcoming, None)
        if held is not None:
            streamer.put(torch.tensor([[held]]))
        streamer.end()


def install_fake_asr(monkeypatch: pytest.MonkeyPatch, words: list[str]) -> FakeAsrRuntime:
    """Fake `NemotronAsrStreamingForRNNT` and its processor, enforcing the
    contract of transformers 5.19 (`processing_/generation_nemotron_asr_
    streaming.py`): the processor derives its chunk sizes from the look-ahead
    with the real formulas, turns audio of any other length into a different
    number of frames, and returns `num_lookahead_tokens`; `generate` needs a
    generator of chunks and `num_lookahead_tokens`, keeps its per-call state in
    attributes of the model object and deletes them when it ends, and rejects a
    chunk that is not exactly the frame count the look-ahead calls for. The
    model holds each word back by one input chunk: after chunk k is pulled it
    has emitted word k - 1, and the last word comes out when the generator ends.
    Words carry their own trailing space."""
    rt = FakeAsrRuntime(words)
    # A subclass per install, so two tests never share a recorder.
    processor = type("Processor", (_AsrProcessor,), {"runtime": rt, "tokenizer": _Tokenizer(words)})
    model = type("Model", (_AsrModel,), {"runtime": rt})

    for name in ("NemotronAsrStreamingForRNNT", "AutoModelForRNNT"):
        monkeypatch.setattr(transformers, name, model, raising=False)
    for name in ("NemotronAsrStreamingProcessor", "AutoProcessor"):
        monkeypatch.setattr(transformers, name, processor, raising=False)
    return rt


class FakeDiarizerRuntime:
    def __init__(self, segments: list[dict]) -> None:
        self.segments = segments
        self.model_loads: list[tuple[str, str]] = []
        self.processor_loads: list[tuple[str, str]] = []
        self.modes: list[str] = []
        self.processor_calls: list[dict] = []
        self.speaker_caches: list[object] = []
        # Per model call, the speaker (column) whose logits were high.
        self.active_columns: list[int] = []
        self.silent = False

    def expected_rows(self) -> list[list[bool]]:
        """The activity the model calls so far should have become: two frames
        per call, one column active."""
        return [
            [column == active for column in range(SPEAKER_COLUMNS)]
            for active in self.active_columns
            for _ in range(2)
        ]


def install_fake_diarizer(
    monkeypatch: pytest.MonkeyPatch, segments: list[dict] | None = None
) -> FakeDiarizerRuntime:
    """Fake `Nemotron3DiarizationForAudioFrameClassification` and its
    processor. Model call k returns two frames of logits with column k % 8
    high and the rest low (all low once `silent` is set), and the cache
    `cache-k`."""
    rt = FakeDiarizerRuntime(segments or [])

    class Processor:
        feature_extractor = _processor_stub()
        num_samples_first_audio_chunk = SAMPLE_RATE // 5
        num_samples_per_audio_chunk = SAMPLE_RATE // 5
        num_mel_frames_per_step = 20
        num_mel_frames_per_audio_chunk = 20

        @classmethod
        def from_pretrained(cls, repo_id: str, revision: str | None = None, **_kwargs):
            rt.processor_loads.append((repo_id, revision))
            return cls()

        def set_streaming_mode(self, streaming_mode: str) -> None:
            rt.modes.append(streaming_mode)

        def audio_chunk_start(self, mel_frame_idx: int) -> int:
            return mel_frame_idx * 160 - 256  # n_fft // 2 before the frame

        def __call__(self, audio, **kwargs) -> _Inputs:
            rt.processor_calls.append(kwargs)
            return _Inputs(input_features=audio, attention_mask=None)

        def extract_speaker_dict(self, logits, attention_mask=None) -> list[list[dict]]:
            return [rt.segments]

    class Model:
        device = "cpu"
        dtype = torch.float32

        @classmethod
        def from_pretrained(cls, repo_id: str, revision: str | None = None, **_kwargs):
            rt.model_loads.append((repo_id, revision))
            return cls()

        def to(self, *_args, **_kwargs):
            return self

        def eval(self):
            return self

        def __call__(self, speaker_cache=None, **_inputs) -> SimpleNamespace:
            call = len(rt.speaker_caches)
            rt.speaker_caches.append(speaker_cache)
            active = call % SPEAKER_COLUMNS
            rt.active_columns.append(active)
            rows = 8 if rt.silent else 2
            logits = torch.full((1, rows, SPEAKER_COLUMNS), _SILENT)
            if not rt.silent:
                logits[:, :, active] = _ACTIVE
            return SimpleNamespace(logits=logits, speaker_cache=f"cache-{call}")

    for name in (
        "Nemotron3DiarizationForAudioFrameClassification",
        "AutoModelForAudioFrameClassification",
    ):
        monkeypatch.setattr(transformers, name, Model, raising=False)
    for name in ("Nemotron3DiarizationProcessor", "AutoProcessor"):
        monkeypatch.setattr(transformers, name, Processor, raising=False)
    return rt

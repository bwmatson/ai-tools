"""What both Transformers backends share: where the model runs and how PCM16
becomes the float audio the processors take."""

import numpy as np
import torch


def torch_device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def move_model(model, device: str) -> None:
    """Move a model to `device`; leaving the GPU also returns its cached blocks."""
    model.to(device)
    if device == "cpu" and torch.cuda.is_available():
        torch.cuda.empty_cache()


def pcm16_to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def audio_window(audio: np.ndarray, base: int, start: int, end: int) -> np.ndarray:
    """Samples `start` to `end` (absolute indices) of audio whose first held
    sample is `base`. A window that starts before the audio does — the
    processors back a chunk up half a transform before its first frame — is
    padded with zeros on the left, so it always has `end - start` samples."""
    pad = max(-start, 0)
    held = audio[max(start, 0) - base : end - base]
    return np.concatenate([np.zeros(pad, dtype=np.float32), held])


def drop_before(audio: np.ndarray, base: int, keep_from: int) -> tuple[np.ndarray, int]:
    """The audio from absolute index `keep_from` on, and its new `base`."""
    keep_from = max(keep_from, base)
    return audio[keep_from - base :], keep_from

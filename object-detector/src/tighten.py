"""Fit a roughly drawn box to the thing inside it, with Segment Anything 2.1 tiny.

The model is given the box and outlines what is in it, whatever it is; the box
around the outline is the answer. It runs on the CPU with ONNX Runtime, about a
second a box, so it never competes for the GPU.
"""

import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from src.models import Box

# What the model takes: a square, normalised as ImageNet.
SIDE = 1024
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
# How much around the box the model sees, and how far past it the outline may go.
CONTEXT = 0.25
SLACK = 0.05


def box_of(mask: np.ndarray, box: Box, width: float, height: float) -> Box:
    """The box around the outline, where `mask` covers a `width` x `height` area
    and `box` is in the same coordinates. The drawn box when there is no outline."""
    rows, columns = mask.shape
    sx, sy = columns / width, rows / height
    gap_x, gap_y = box.width * SLACK, box.height * SLACK
    left, top = max(0, int((box.x - gap_x) * sx)), max(0, int((box.y - gap_y) * sy))
    right = int((box.x + box.width + gap_x) * sx) + 1
    bottom = int((box.y + box.height + gap_y) * sy) + 1
    inside = mask[top:bottom, left:right]
    # A couple of stray pixels don't stretch the box.
    across = np.flatnonzero(inside.sum(axis=0) > 2)
    down = np.flatnonzero(inside.sum(axis=1) > 2)
    if not len(across) or not len(down):
        return box
    x, y = (left + across[0]) / sx, (top + down[0]) / sy
    return box.model_copy(
        update={
            "x": float(x),
            "y": float(y),
            "width": float((left + across[-1] + 1) / sx - x),
            "height": float((top + down[-1] + 1) / sy - y),
        }
    )


class Tightener:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._sessions: tuple[Any, Any] | None = None
        # One box at a time: each already uses the cores it is given.
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return (self.folder / "vision_encoder.onnx").is_file()

    def _load(self) -> tuple[Any, Any]:
        if self._sessions is None:
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = 8
            self._sessions = tuple(
                ort.InferenceSession(
                    self.folder / f"{part}.onnx", options, providers=["CPUExecutionProvider"]
                )
                for part in ("vision_encoder", "prompt_encoder_mask_decoder")
            )
        return self._sessions

    def tighten(self, image: Image.Image, box: Box) -> Box:
        """`image` upright and RGB, `box` in its pixels."""
        left = max(0, int(box.x - box.width * CONTEXT))
        top = max(0, int(box.y - box.height * CONTEXT))
        right = min(image.width, int(box.x + box.width * (1 + CONTEXT)) + 1)
        bottom = min(image.height, int(box.y + box.height * (1 + CONTEXT)) + 1)
        crop = image.crop((left, top, right, bottom))
        pixels = np.asarray(crop.resize((SIDE, SIDE), Image.Resampling.BILINEAR), np.float32)
        pixels = ((pixels / 255 - MEAN) / STD).transpose(2, 0, 1)[None]
        inner = box.model_copy(update={"x": box.x - left, "y": box.y - top})
        sx, sy = SIDE / crop.width, SIDE / crop.height
        prompt = [
            inner.x * sx,
            inner.y * sy,
            (inner.x + inner.width) * sx,
            (inner.y + inner.height) * sy,
        ]
        with self._lock:
            encoder, decoder = self._load()
            embeddings = encoder.run(None, {"pixel_values": pixels})
            scores, masks = decoder.run(
                ["iou_scores", "pred_masks"],
                {
                    "input_points": np.zeros((1, 1, 0, 2), np.float32),
                    "input_labels": np.zeros((1, 1, 0), np.int64),
                    "input_boxes": np.array([[prompt]], np.float32),
                    **{f"image_embeddings.{i}": e for i, e in enumerate(embeddings)},
                },
            )
        best = masks[0, 0, int(scores[0, 0].argmax())]
        mask = np.asarray(Image.fromarray(best).resize((SIDE, SIDE), Image.Resampling.BILINEAR)) > 0
        found = box_of(mask, inner, crop.width, crop.height)
        return found.model_copy(update={"x": found.x + left, "y": found.y + top})

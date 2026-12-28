"""SigLIP 2 (Google): pictures and words in one space."""

import math

import torch
from PIL import Image
from transformers import AutoModel, AutoProcessor

from src.ml.vision.interfaces import TextMatcher, Vector

# The wording its maker uses to compare a name with pictures.
PROMPT = "a photo of {}."
# The length of the text it was trained on.
TOKENS = 64


class Siglip2(TextMatcher):
    MODEL = "google/siglip2-base-patch16-224"

    def __init__(self) -> None:
        self.processor = AutoProcessor.from_pretrained(self.MODEL)
        self.model = AutoModel.from_pretrained(self.MODEL).to("cuda").eval()
        self.scale = math.exp(self.model.logit_scale.item())
        self.bias = self.model.logit_bias.item()

    def _unit(self, output) -> list[Vector]:
        # Newer transformers wrap the pooled vectors in an output object.
        pooled = getattr(output, "pooler_output", output)
        return torch.nn.functional.normalize(pooled, dim=-1).cpu().tolist()

    def embed(self, images: list[Image.Image]) -> list[Vector]:
        inputs = self.processor(images=images, return_tensors="pt").to("cuda")
        with torch.no_grad():
            return self._unit(self.model.get_image_features(**inputs))

    def embed_text(self, text: str) -> Vector:
        inputs = self.processor(
            text=[PROMPT.format(text.lower())],
            padding="max_length",
            max_length=TOKENS,
            truncation=True,
            return_tensors="pt",
        ).to("cuda")
        with torch.no_grad():
            return self._unit(self.model.get_text_features(**inputs))[0]

    def probability(self, likeness: float) -> float:
        return 1 / (1 + math.exp(-(likeness * self.scale + self.bias)))

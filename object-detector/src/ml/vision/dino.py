"""DINOv2 and DINOv3 (Meta): what a picture looks like."""

import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModel

from src.ml.vision.interfaces import ImageEmbedder, Vector


class Dinov2(ImageEmbedder):
    MODEL = "facebook/dinov2-base"

    def __init__(self) -> None:
        self.processor = AutoImageProcessor.from_pretrained(self.MODEL)
        self.model = AutoModel.from_pretrained(self.MODEL).to("cuda").eval()

    def embed(self, images: list[Image.Image]) -> list[Vector]:
        inputs = self.processor(images=images, return_tensors="pt").to("cuda")
        with torch.no_grad():
            # The first token stands for the whole picture, in both versions.
            vectors = self.model(**inputs).last_hidden_state[:, 0]
        return torch.nn.functional.normalize(vectors, dim=-1).cpu().tolist()


class Dinov3(Dinov2):
    """Given only to a Hugging Face account that has accepted its license."""

    MODEL = "facebook/dinov3-vitb16-pretrain-lvd1689m"

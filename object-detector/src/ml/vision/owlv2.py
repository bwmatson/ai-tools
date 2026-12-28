"""OWLv2 (Google): boxes for words, and boxes for anything that looks like a thing."""

import torch
from PIL import Image
from transformers import Owlv2ForObjectDetection, Owlv2Processor

from src.ml.merge import Candidate
from src.ml.vision.interfaces import BoxFinder, Corners, RegionProposer, within

MODEL = "google/owlv2-base-patch16-ensemble"
# How many regions are proposed. Many of the best overlap, so more than are wanted.
PROPOSED = 200


def _load() -> tuple[Owlv2Processor, Owlv2ForObjectDetection]:
    processor = Owlv2Processor.from_pretrained(MODEL)
    return processor, Owlv2ForObjectDetection.from_pretrained(MODEL).to("cuda").eval()


class Owlv2Finder(BoxFinder):
    MODEL = MODEL
    # On 30 aquarium photos: 0.35 found 63% of the animals with half its boxes
    # right; 0.25 found 66% with 42% right.
    THRESHOLD = 0.35

    def __init__(self, words: dict[str, str]) -> None:
        self.processor, self.model = _load()
        self.classes, self.words = list(words), list(words.values())

    def candidates(self, image: Image.Image, floor: float) -> list[Candidate]:
        # All the words at once: the photo is only encoded once.
        inputs = self.processor(text=[self.words], images=image, return_tensors="pt").to("cuda")
        with torch.no_grad():
            outputs = self.model(**inputs)
        # OWLv2 pads pictures to a square before resizing.
        side = max(image.size)
        found = self.processor.post_process_grounded_object_detection(
            outputs, threshold=floor, target_sizes=torch.tensor([[side, side]], device="cuda")
        )[0]
        return [
            within(self.classes[label], score, corners, image.size)
            for corners, score, label in zip(
                found["boxes"].tolist(),
                found["scores"].tolist(),
                found["labels"].tolist(),
                strict=True,
            )
        ]


class Owlv2Proposer(RegionProposer):
    MODEL = MODEL

    @property
    def key(self) -> str:
        return "owlv2"

    def __init__(self) -> None:
        self.processor, self.model = _load()

    def propose(self, image: Image.Image) -> list[Corners]:
        pixels = self.processor(images=image, return_tensors="pt").to("cuda")["pixel_values"]
        with torch.no_grad():
            feature_map = self.model.image_embedder(pixel_values=pixels)[0]
            features = feature_map.flatten(1, 2)
            scores = self.model.objectness_predictor(features)[0]
            found = self.model.box_predictor(features, feature_map)[0]
        best = scores.topk(min(PROPOSED, len(scores))).indices
        width, height = image.size
        side = max(width, height)
        return [
            (
                max((cx - w / 2) * side, 0),
                max((cy - h / 2) * side, 0),
                min((cx + w / 2) * side, width),
                min((cy + h / 2) * side, height),
            )
            for cx, cy, w, h in found[best].tolist()
        ]

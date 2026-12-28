"""Suggested boxes before there is a trained model: OWLv2 searches for each class
by its name.

A class name it can't picture finds nothing. Looking for things like the boxed
examples was tried instead, and couldn't tell a right region from a wrong one on
real photos.
"""

from pathlib import Path

from src.ml.merge import Candidate, best
from src.ml.similar import open_upright
from src.models import Box

MODEL = "google/owlv2-base-patch16-ensemble"
# On 30 aquarium photos: 0.35 found 63% of the animals with half its boxes right;
# 0.25 found 66% with 42% right.
THRESHOLD = 0.35
MOST_BOXES = 30


def boxes_of(found: list[Candidate]) -> list[Box]:
    """One suggestion a thing, under whichever name the model is surest of."""
    return [
        Box(
            class_name=c.class_name,
            x=c.x1,
            y=c.y1,
            width=c.x2 - c.x1,
            height=c.y2 - c.y1,
            suggested=True,
            score=c.score,
        )
        for c in best(found, MOST_BOXES)
        if c.x2 - c.x1 >= 4 and c.y2 - c.y1 >= 4
    ]


class NameFinder:
    def __init__(self, classes: list[str]) -> None:
        import torch
        from transformers import Owlv2ForObjectDetection, Owlv2Processor

        self.torch = torch
        self.processor = Owlv2Processor.from_pretrained(MODEL)
        self.model = Owlv2ForObjectDetection.from_pretrained(MODEL).to("cuda").eval()
        self.classes = classes

    def find(self, path: Path) -> list[Box]:
        image = open_upright(path)
        width, height = image.size
        # All the names at once: the photo is only encoded once.
        inputs = self.processor(text=[self.classes], images=image, return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            outputs = self.model(**inputs)
        # OWLv2 pads pictures to a square before resizing.
        side = max(width, height)
        found = self.processor.post_process_grounded_object_detection(
            outputs,
            threshold=THRESHOLD,
            target_sizes=self.torch.tensor([[side, side]], device="cuda"),
        )[0]
        return boxes_of(
            [
                Candidate(
                    class_name=self.classes[label],
                    score=score,
                    x1=max(x1, 0),
                    y1=max(y1, 0),
                    x2=min(x2, width),
                    y2=min(y2, height),
                )
                for (x1, y1, x2, y2), score, label in zip(
                    found["boxes"].tolist(),
                    found["scores"].tolist(),
                    found["labels"].tolist(),
                    strict=True,
                )
            ]
        )

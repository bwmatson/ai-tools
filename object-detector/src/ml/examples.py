"""Suggested boxes before there is a trained model.

OWLv2, shown the examples, proposes many regions; its scores are only relative to
the best in each picture, so DINOv2 decides which really look like an example,
and of which class.
"""

from pathlib import Path

from PIL import Image, ImageOps

from src.ml.merge import Candidate, best
from src.models import Box

MODEL = "google/owlv2-base-patch16-ensemble"
# OWLv2's own bar for a region to be looked at, relative to the picture's best.
PROPOSE = 0.9
# How alike (DINOv2, cosine) a region and an example must be. Chosen on synthetic
# shapes: of 16, 14 were found among 19 suggestions; 0.8 found 15 among 38.
LIKE_EXAMPLE = 0.85
MOST_BOXES = 30
EMBED_BATCH = 32
BY_NAME = 0.25
EXAMPLES_PER_CLASS = 3


def open_upright(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


class ExampleFinder:
    """Finds things like the boxed examples; a class without any is searched by name."""

    def __init__(self, classes: list[str], examples: dict[str, list[Image.Image]]) -> None:
        import torch
        from transformers import Owlv2ForObjectDetection, Owlv2Processor

        from src.ml.similar import dinov2_images

        self.torch = torch
        self.processor = Owlv2Processor.from_pretrained(MODEL)
        self.model = Owlv2ForObjectDetection.from_pretrained(MODEL).to("cuda").eval()
        self.classes = classes
        self.examples = examples
        self.embed = dinov2_images()
        self.vectors = {name: self._embed(crops) for name, crops in examples.items() if crops}

    def _embed(self, images: list[Image.Image]):
        vectors = []
        for start in range(0, len(images), EMBED_BATCH):
            vectors += self.embed(images[start : start + EMBED_BATCH])
        return self.torch.tensor(vectors)

    def _sizes(self, image: Image.Image):
        # OWLv2 pads pictures to a square before resizing.
        side = max(image.size)
        return self.torch.tensor([[side, side]], device="cuda")

    def _like(self, image: Image.Image, example: Image.Image):
        inputs = self.processor(images=image, query_images=example, return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            outputs = self.model.image_guided_detection(**inputs)
        return self.processor.post_process_image_guided_detection(
            outputs, threshold=PROPOSE, nms_threshold=0.3, target_sizes=self._sizes(image)
        )[0]

    def _named(self, image: Image.Image, name: str):
        inputs = self.processor(text=[[name]], images=image, return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            outputs = self.model(**inputs)
        return self.processor.post_process_grounded_object_detection(
            outputs, threshold=BY_NAME, target_sizes=self._sizes(image)
        )[0]

    def _proposed(self, image: Image.Image) -> list[tuple[float, ...]]:
        """Regions OWLv2 thinks are like any example, cut to the picture."""
        width, height = image.size
        regions = []
        for examples in self.examples.values():
            for example in examples:
                for x1, y1, x2, y2 in self._like(image, example)["boxes"].tolist():
                    x1, y1, x2, y2 = max(x1, 0), max(y1, 0), min(x2, width), min(y2, height)
                    if x2 - x1 >= 4 and y2 - y1 >= 4:
                        regions.append((x1, y1, x2, y2))
        return regions

    def _by_example(self, image: Image.Image) -> list[Candidate]:
        regions = self._proposed(image)
        if not regions:
            return []
        seen = self._embed([image.crop(tuple(round(v) for v in r)) for r in regions])
        names = list(self.vectors)
        # For each region, its closest example of each class.
        alike = self.torch.stack([(seen @ self.vectors[n].T).amax(1) for n in names], 1)
        scores, classes = alike.max(1)
        return [
            Candidate(class_name=names[c], score=s, x1=r[0], y1=r[1], x2=r[2], y2=r[3])
            for r, s, c in zip(regions, scores.tolist(), classes.tolist(), strict=True)
            if s >= LIKE_EXAMPLE
        ]

    def find(self, path: Path) -> list[Box]:
        image = open_upright(path)
        width, height = image.size
        found = best(self._by_example(image), MOST_BOXES) if self.vectors else []
        for name in self.classes:
            if name in self.vectors:
                continue
            named = [
                Candidate(
                    class_name=name,
                    score=score,
                    x1=max(x1, 0),
                    y1=max(y1, 0),
                    x2=min(x2, width),
                    y2=min(y2, height),
                )
                for (x1, y1, x2, y2), score in zip(
                    *(self._named(image, name)[k].tolist() for k in ("boxes", "scores")),
                    strict=True,
                )
            ]
            found += best(named, MOST_BOXES)
        return [
            Box(
                class_name=c.class_name,
                x=c.x1,
                y=c.y1,
                width=c.x2 - c.x1,
                height=c.y2 - c.y1,
                suggested=True,
            )
            for c in found
            if c.x2 - c.x1 >= 4 and c.y2 - c.y1 >= 4
        ]

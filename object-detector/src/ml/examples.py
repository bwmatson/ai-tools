"""Suggested boxes before there is a trained model: OWLv2, shown examples."""

from pathlib import Path

from PIL import Image, ImageOps

from src.models import Box

MODEL = "google/owlv2-base-patch16-ensemble"
# Image-guided scores are relative to the best match in the picture, so a high bar.
LIKE_EXAMPLE = 0.9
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

        self.torch = torch
        self.processor = Owlv2Processor.from_pretrained(MODEL)
        self.model = Owlv2ForObjectDetection.from_pretrained(MODEL).to("cuda").eval()
        self.classes = classes
        self.examples = examples

    def _sizes(self, image: Image.Image):
        # OWLv2 pads pictures to a square before resizing.
        side = max(image.size)
        return self.torch.tensor([[side, side]], device="cuda")

    def _like(self, image: Image.Image, example: Image.Image):
        inputs = self.processor(images=image, query_images=example, return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            outputs = self.model.image_guided_detection(**inputs)
        return self.processor.post_process_image_guided_detection(
            outputs, threshold=LIKE_EXAMPLE, nms_threshold=0.3, target_sizes=self._sizes(image)
        )[0]

    def _named(self, image: Image.Image, name: str):
        inputs = self.processor(text=[[name]], images=image, return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            outputs = self.model(**inputs)
        return self.processor.post_process_grounded_object_detection(
            outputs, threshold=BY_NAME, target_sizes=self._sizes(image)
        )[0]

    def find(self, path: Path) -> list[Box]:
        from torchvision.ops import nms

        image = open_upright(path)
        width, height = image.size
        boxes = []
        for name in self.classes:
            examples = self.examples.get(name)
            results = (
                [self._like(image, e) for e in examples]
                if examples
                else [self._named(image, name)]
            )
            found = self.torch.cat([r["boxes"] for r in results])
            if not len(found):
                continue
            scores = self.torch.cat([r["scores"] for r in results])
            for index in nms(found.float(), scores.float(), 0.4)[:20].tolist():
                x1, y1, x2, y2 = found[index].tolist()
                x1, y1, x2, y2 = max(x1, 0), max(y1, 0), min(x2, width), min(y2, height)
                if x2 - x1 >= 4 and y2 - y1 >= 4:
                    boxes.append(
                        Box(
                            class_name=name,
                            x=x1,
                            y=y1,
                            width=x2 - x1,
                            height=y2 - y1,
                            suggested=True,
                        )
                    )
        return boxes

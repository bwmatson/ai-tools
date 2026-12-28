"""SAM 3 (Meta): boxes for words. Its weights are given only to a Hugging Face
account that has accepted the SAM License; see the README."""

import torch
from PIL import Image
from transformers import Sam3Model, Sam3Processor

from src.ml.merge import Candidate
from src.ml.vision.interfaces import BoxFinder, within


class Sam3Finder(BoxFinder):
    MODEL = "facebook/sam3"
    # The best single one on labelled aquarium photos (docs/follow-on.md): its makers'
    # examples use 0.5, which let more wrong boxes through.
    THRESHOLD = 0.69

    def __init__(self, words: dict[str, str]) -> None:
        self.processor, self.model = self.load()
        # The words are the same for every photo, so they are read once.
        self.prompts = {}
        for name, text in words.items():
            inputs = self.processor(text=text, return_tensors="pt").to(self.model.device)
            with torch.no_grad():
                embeds = self.model.get_text_features(**inputs)
            self.prompts[name] = (embeds, inputs["attention_mask"])

    def load(self) -> tuple[Sam3Processor, Sam3Model]:
        # Half precision: the outlines it also draws are not used.
        model = Sam3Model.from_pretrained(self.MODEL, dtype=torch.bfloat16)
        return Sam3Processor.from_pretrained(self.MODEL), model.to("cuda").eval()

    def candidates(self, image: Image.Image, floor: float) -> list[Candidate]:
        width, height = image.size
        inputs = self.processor(images=image, return_tensors="pt").to(self.model.device)
        found = []
        with torch.no_grad():
            pixels = inputs["pixel_values"].to(self.model.dtype)
            seen = self.model.get_vision_features(pixel_values=pixels)
            # It takes one description at a time; the photo is only encoded once.
            for name, (embeds, mask) in self.prompts.items():
                outputs = self.model(vision_embeds=seen, text_embeds=embeds, attention_mask=mask)
                # Its post-processing would scale the boxes on another device.
                result = self.processor.image_processor.post_process_object_detection(
                    outputs, threshold=floor
                )[0]
                boxes, scores = result["boxes"].float(), result["scores"].float()
                found += [
                    within(
                        name, sure, (x1 * width, y1 * height, x2 * width, y2 * height), image.size
                    )
                    for (x1, y1, x2, y2), sure in zip(boxes.tolist(), scores.tolist(), strict=True)
                ]
        return found

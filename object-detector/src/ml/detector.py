"""RF-DETR: training, and finding boxes with a trained checkpoint."""

import csv
import json
import os
from pathlib import Path

from PIL import Image, ImageOps

from src.ml.dataset import ANNOTATIONS
from src.ml.score import Prediction, Score, score
from src.models import Box, TrainParams, Variant

BEST = "checkpoint_best_total.pth"


def _in_weights(data_dir: Path) -> None:
    """RF-DETR downloads its starting weights into RF_HOME."""
    os.environ.setdefault("RF_HOME", str(data_dir / "weights"))
    (data_dir / "weights").mkdir(parents=True, exist_ok=True)


def require_gpu() -> None:
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("no GPU found: training and inference need one")


def train(dataset: Path, output: Path, settings: TrainParams, data_dir: Path) -> Path:
    """Train on a snapshot; the best checkpoint's path."""
    require_gpu()
    _in_weights(data_dir)
    import rfdetr

    variants = {
        Variant.NANO: rfdetr.RFDETRNano,
        Variant.SMALL: rfdetr.RFDETRSmall,
        Variant.MEDIUM: rfdetr.RFDETRMedium,
    }
    options = settings.model_dump(exclude={"variant"})
    variants[settings.variant]().train(
        dataset_dir=str(dataset),
        output_dir=str(output),
        num_workers=2,
        tensorboard=False,
        run_test=False,
        **options,
    )
    best = output / BEST
    if not best.exists():
        raise RuntimeError(
            "training wrote no best checkpoint: the model never found anything on the "
            "validation images. Label more images or train for longer."
        )
    return best


def fetch_weights(data_dir: Path) -> None:
    """Download every variant's starting weights, for the offline sandbox."""
    _in_weights(data_dir)
    import rfdetr

    for model in (rfdetr.RFDETRNano, rfdetr.RFDETRSmall, rfdetr.RFDETRMedium):
        model(device="cpu")


def _add_row(rows: dict[int, dict[str, float]], row: dict[str, str]) -> None:
    """Gather a CSV row's figures under its epoch."""
    values = rows.setdefault(int(float(row.pop("epoch", 0) or 0)), {})
    for name, value in row.items():
        if value and name != "step":
            values[name] = float(value)


def epoch_metrics(output: Path) -> dict[int, dict[str, float]]:
    path = output / "metrics.csv"
    rows: dict[int, dict[str, float]] = {}
    if path.exists():
        with path.open() as file:
            for row in csv.DictReader(file):
                _add_row(rows, row)
    return rows


class Detector:
    def __init__(self, checkpoint: Path, classes: list[str], data_dir: Path) -> None:
        require_gpu()
        _in_weights(data_dir)
        import rfdetr

        # Safe loading only: a checkpoint is never unpickled in full.
        self.model = rfdetr.RFDETR.from_checkpoint(checkpoint)
        self.classes = classes

    def find(self, path: Path, threshold: float) -> list[tuple[Box, float]]:
        with Image.open(path) as image:
            picture = ImageOps.exif_transpose(image).convert("RGB")
        found = self.model.predict(picture, threshold=threshold, include_source_image=False)
        names = found.data.get("class_name")
        boxes = []
        for index, (x1, y1, x2, y2) in enumerate(found.xyxy.tolist()):
            name = str(names[index]) if names is not None else None
            if name not in self.classes:
                continue
            x1, y1 = max(x1, 0), max(y1, 0)
            if x2 - x1 < 1 or y2 - y1 < 1:
                continue
            box = Box(class_name=name, x=x1, y=y1, width=x2 - x1, height=y2 - y1, suggested=True)
            boxes.append((box, float(found.confidence[index])))
        return boxes

    def evaluate(self, split: Path, thresholds: dict[str, float] | None = None) -> Score:
        """How it does on a snapshot's split; see `score` for `thresholds`."""
        annotations = json.loads((split / ANNOTATIONS).read_text())
        category = {c["name"]: c["id"] for c in annotations["categories"]}
        predictions = [
            Prediction(
                image_id=image["id"],
                category_id=category[box.class_name],
                bbox=[box.x, box.y, box.width, box.height],
                score=confidence,
            )
            for image in annotations["images"]
            for box, confidence in self.find(split / image["file_name"], 0.001)
            # An older model may know a class the project has since dropped.
            if box.class_name in category
        ]
        return score(split / ANNOTATIONS, predictions, thresholds)

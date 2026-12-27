"""COCO mean average precision from predictions, with no model involved."""

import contextlib
import io
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    image_id: int
    category_id: int
    bbox: list[float] = Field(min_length=4, max_length=4)
    score: float = Field(ge=0, le=1)


class Score(BaseModel):
    model_config = ConfigDict(frozen=True)

    map50_95: float
    map50: float


def score(annotations: Path, predictions: list[Prediction]) -> Score:
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    truth_data = json.loads(annotations.read_text())
    ids = {image["id"] for image in truth_data["images"]}
    found = [p.model_dump() for p in predictions if p.image_id in ids]
    if not found or not truth_data["annotations"]:
        return Score(map50_95=0.0, map50=0.0)
    with contextlib.redirect_stdout(io.StringIO()):
        truth = COCO()
        truth.dataset = {"info": {}, "licenses": [], **truth_data}
        truth.createIndex()
        run = COCOeval(truth, truth.loadRes(found), "bbox")
        run.evaluate()
        run.accumulate()
        run.summarize()
    return Score(map50_95=max(float(run.stats[0]), 0.0), map50=max(float(run.stats[1]), 0.0))

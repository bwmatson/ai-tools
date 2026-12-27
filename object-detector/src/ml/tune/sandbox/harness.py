"""Inside the sandbox: `harness.run(...)` trains on /input and saves what the host scores."""

import json
import os
import shutil
from pathlib import Path

ALLOWED = {
    "variant",
    "epochs",
    "batch_size",
    "grad_accum_steps",
    "lr",
    "lr_encoder",
    "weight_decay",
}


def run(
    variant: str = "medium",
    epochs: int = 30,
    batch_size: int = 4,
    grad_accum_steps: int = 4,
    lr: float = 1e-4,
    lr_encoder: float = 1.5e-4,
    weight_decay: float = 1e-4,
) -> None:
    settings = {k: v for k, v in locals().items() if k in ALLOWED}
    # /weights is read-only so a script can't change what the host will load.
    shutil.copytree("/weights", "/tmp/weights", dirs_exist_ok=True)
    os.environ["RF_HOME"] = "/tmp/weights"

    import rfdetr
    from PIL import Image

    model_class = {
        "nano": rfdetr.RFDETRNano,
        "small": rfdetr.RFDETRSmall,
        "medium": rfdetr.RFDETRMedium,
    }[variant]
    options = {k: v for k, v in settings.items() if k != "variant"}
    model_class().train(
        dataset_dir="/input",
        output_dir="/tmp/run",
        num_workers=2,
        tensorboard=False,
        run_test=False,
        **options,
    )
    model = rfdetr.RFDETR.from_checkpoint("/tmp/run/checkpoint_best_total.pth")

    valid = json.loads(Path("/input/valid/_annotations.coco.json").read_text())
    category = {c["name"]: c["id"] for c in valid["categories"]}
    predictions = []
    for image in valid["images"]:
        picture = Image.open(f"/input/valid/{image['file_name']}").convert("RGB")
        found = model.predict(picture, threshold=0.001, include_source_image=False)
        names = found.data.get("class_name", [])
        for (x1, y1, x2, y2), name, confidence in zip(
            found.xyxy.tolist(), names, found.confidence.tolist(), strict=False
        ):
            if str(name) in category:
                predictions.append(
                    {
                        "image_id": image["id"],
                        "category_id": category[str(name)],
                        "bbox": [x1, y1, x2 - x1, y2 - y1],
                        "score": confidence,
                    }
                )
    Path("/working/settings.json").write_text(json.dumps(settings))
    Path("/working/predictions.json").write_text(json.dumps(predictions))
    print(f"trained with {settings}; {len(predictions)} predictions on the validation photos")

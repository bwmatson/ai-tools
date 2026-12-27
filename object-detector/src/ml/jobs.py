"""What each kind of job does. Run in its own process so GPU memory is freed after."""

from pydantic import BaseModel

from src import folders
from src.ml import dataset
from src.ml.api import Api
from src.ml.guard import Guard
from src.ml.settings import MlSettings
from src.models import (
    JOB_PARAMS,
    Box,
    ImageRecord,
    Job,
    JobKind,
    JobUpdate,
    PromoteParams,
    SimilarParams,
    SuggestParams,
    TrainJob,
    TrainParams,
)


class Context(BaseModel, arbitrary_types_allowed=True):
    settings: MlSettings
    api: Api
    guard: Guard
    job: Job

    @property
    def root(self) -> folders.Root:
        return folders.Root(path=self.settings.images_root, excluded=self.settings.excluded)

    def say(self, message: str) -> None:
        print(message, flush=True)
        self.api.update_job(self.job.id, JobUpdate(message=message))


def similar(context: Context, params: SimilarParams) -> dict:
    from src.ml.similar import Cache, dinov2, rank

    context.guard.acquire(context.settings.infer_free_mib)
    context.say("comparing images")
    cache = Cache(context.settings.data_dir / "embeddings.sqlite")
    ranked = rank(context.root, params.folder, params.examples, params.limit, cache, dinov2())
    return {"folder": params.folder, "images": ranked}


def _crops(context: Context, images: list[ImageRecord], classes: list[str]) -> dict:
    """A few boxed examples of each class, cut out of the labelled photos."""
    from src.ml.examples import EXAMPLES_PER_CLASS, open_upright

    crops: dict[str, list] = {name: [] for name in classes}
    for image in images:
        if not image.done:
            continue
        picture = None
        for box in sorted(image.boxes, key=lambda b: -b.width * b.height):
            if len(crops.get(box.class_name, [None] * 99)) >= EXAMPLES_PER_CLASS:
                continue
            picture = picture or open_upright(folders.image_path(context.root, image.path))
            area = (box.x, box.y, box.x + box.width, box.y + box.height)
            crops[box.class_name].append(picture.crop(tuple(round(v) for v in area)))
    return crops


def suggest(context: Context, params: SuggestParams) -> dict:
    from src.ml.registry import Registry

    project = context.api.project(params.project_id)
    images = context.api.images(params.project_id)
    # Only photos nobody has touched.
    waiting = [i for i in images if not i.done and all(b.suggested for b in i.boxes)]
    if not waiting:
        return {"images": 0, "boxes": 0, "model": "none needed"}
    registry = Registry(context.settings.tracking_uri)
    champion = registry.champion(params.project_id)
    context.guard.acquire(context.settings.infer_free_mib)

    if champion:
        from src.ml.detector import Detector

        checkpoint, classes = registry.fetch(champion, context.settings.data_dir / "models")
        detector = Detector(checkpoint, classes, context.settings.data_dir)
        used = f"champion (version {champion.version})"

        def find(path) -> list[Box]:
            return [box for box, _ in detector.find(path, params.threshold)]

    else:
        from src.ml.examples import ExampleFinder

        finder = ExampleFinder(project.classes, _crops(context, images, project.classes))
        used, find = "OWLv2", finder.find

    total = boxes = 0
    for count, image in enumerate(waiting[: params.limit], start=1):
        try:
            found = find(folders.image_path(context.root, image.path))
        except (OSError, folders.OutsideRoot) as error:
            print(f"skipped {image.path}: {error}")
            continue
        found = [b for b in found if b.class_name in project.classes]
        if context.api.suggest(params.project_id, image.position, found):
            total += bool(found)
            boxes += len(found)
        if count % 10 == 0:
            context.say(f"{count} of {min(len(waiting), params.limit)} images")
    return {"images": total, "boxes": boxes, "model": used}


def train_and_register(
    context: Context, project_id: int, settings: TrainParams, snapshot: dataset.Snapshot
) -> dict:
    """Train on the GPU (already acquired), score, and register a new version."""
    from src.ml import detector
    from src.ml.registry import Registry

    data = context.settings.data_dir
    registry = Registry(context.settings.tracking_uri)  # fail now, not after training
    output = data / "runs" / str(context.job.id)
    context.say(f"training on snapshot {snapshot.hash}: {dict(snapshot.counts)}")
    best = detector.train(snapshot.path, output, settings, data)

    context.say("scoring")
    model = detector.Detector(best, snapshot.classes, data)
    final: dict[str, float] = {}
    for split in (dataset.Split.VALID, dataset.Split.TEST):
        if snapshot.counts[split]:
            result = model.evaluate(snapshot.path / split)
            final |= {f"{split}_map50_95": result.map50_95, f"{split}_map50": result.map50}

    logged = {**settings.model_dump(mode="json"), "dataset_hash": snapshot.hash}
    version = registry.record(
        project_id, snapshot.classes, logged, detector.epoch_metrics(output), final, best
    )
    # MLflow has the checkpoint now; training leaves several GB behind.
    for checkpoint in [*output.glob("*.pth"), *output.glob("*.ckpt")]:
        checkpoint.unlink()
    return {"version": version.version, "run_id": version.run_id, "dataset": snapshot.hash, **final}


def take_snapshot(context: Context, project_id: int) -> dataset.Snapshot:
    project = context.api.project(project_id)
    images = context.api.images(project_id)
    return dataset.snapshot(
        context.root, context.settings.data_dir, project_id, project.classes, images
    )


def train(context: Context, params: TrainJob) -> dict:
    snapshot = take_snapshot(context, params.project_id)
    context.guard.acquire(context.settings.train_free_mib)
    return train_and_register(context, params.project_id, params.settings, snapshot)


def promote(context: Context, params: PromoteParams) -> dict:
    from src.ml.registry import Registry

    Registry(context.settings.tracking_uri).promote(params.project_id, params.version)
    return {"champion": params.version}


def tune(context: Context, params: BaseModel) -> dict:
    from src.ml.tune.agent import tune as run_tune

    return run_tune(context, params)


HANDLERS = {
    JobKind.SIMILAR: similar,
    JobKind.SUGGEST: suggest,
    JobKind.TRAIN: train,
    JobKind.TUNE: tune,
    JobKind.PROMOTE: promote,
}


def run(context: Context) -> dict:
    params = JOB_PARAMS[context.job.kind].model_validate(context.job.params)
    with context.guard.exclusive():
        return HANDLERS[context.job.kind](context, params)

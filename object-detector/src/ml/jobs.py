"""What each kind of job does. Run in its own process so GPU memory is freed after."""

import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from src import folders
from src.clues import Looked, Matcher
from src.ml import dataset, vision
from src.ml.api import Api
from src.ml.doubts import doubts, unlabelled
from src.ml.gpu import Gpu
from src.ml.merge import confidence
from src.ml.settings import MlSettings
from src.ml.sources import CHAMPION_THRESHOLD, ByName, Champion, Source, candidate, suggestion
from src.models import (
    JOB_PARAMS,
    Box,
    Finding,
    ImageRecord,
    Job,
    JobKind,
    JobUpdate,
    ModeKind,
    PrioritiseParams,
    Project,
    PromoteParams,
    SimilarParams,
    SuggestParams,
    TrainJob,
    TrainParams,
)


class Context(BaseModel, arbitrary_types_allowed=True):
    settings: MlSettings
    api: Api
    gpu: Gpu
    job: Job

    @property
    def root(self) -> folders.Root:
        return folders.Root(path=self.settings.images_root, excluded=self.settings.excluded)

    def say(self, message: str, progress: float | None = None) -> None:
        print(message, flush=True)
        self.api.update_job(self.job.id, JobUpdate(message=message, progress=progress))


# Every candidate's score is needed to combine rankings, not only the best.
EVERY = sys.maxsize


def _progress(context: Context, what: str) -> Callable[[int, int], None]:
    return lambda done, of: context.say(f"{what}: {done} of {of} images", done / of)


def by_words(context: Context, params: SimilarParams, limit: int) -> list[dict]:
    from src.ml.by_text import rank_text

    matcher = vision.matcher(context.settings.matcher)
    looked = _progress(context, f'looked for "{params.text}"')
    return rank_text(context.root, params.folder, params.text, limit, matcher, looked)


def by_examples(context: Context, params: SimilarParams, limit: int) -> list[dict]:
    """Photos are compared whole with every example. Where examples have boxes, the
    parts of each photo are compared with those too, and the two weigh equally."""
    from src.ml.regions import cache_key, mixed, rank_regions
    from src.ml.similar import Cache, by_path, rank

    boxed = {p: b for p, b in params.example_boxes.items() if p in params.examples and b}
    embedder = vision.embedder(context.settings.embedder)
    by_region = []
    if boxed:
        proposer = vision.proposer(context.settings.proposer)
        by_region = rank_regions(
            context.root,
            params.folder,
            boxed,
            EVERY,
            Cache(context.root, cache_key(proposer, embedder)),
            proposer.propose,
            embedder.embed,
            _progress(context, "compared regions"),
            skip=tuple(params.examples),
        )
    by_photo = rank(
        context.root,
        params.folder,
        params.examples,
        EVERY,
        Cache(context.root, embedder.key),
        by_path(embedder.embed),
        _progress(context, "compared whole photos"),
    )
    return mixed(by_region, by_photo, limit)


def similar(context: Context, params: SimilarParams) -> dict:
    from src.ml.regions import side_by_side

    context.gpu.acquire(context.settings.infer_free_mib)
    # Listing a large folder takes minutes and says nothing else.
    context.say(f"listing the images under {params.folder}")
    count = len(folders.images_under(context.root, params.folder))
    context.say(f"comparing {count} images")
    worded = bool(params.text.strip())
    if worded and params.examples:
        found = side_by_side(by_examples(context, params, EVERY), by_words(context, params, EVERY))
    elif worded:
        found = by_words(context, params, params.limit)
    else:
        found = by_examples(context, params, params.limit)
    return {
        "folder": params.folder,
        "images": found,
        "text": params.text.strip(),
        "examples": params.examples,
        "boxed_examples": sum(bool(params.example_boxes.get(p)) for p in params.examples),
    }


# Low enough that a doubtful box still gets its real confidence.
SCORE_FLOOR = 0.05
EPOCH_POLL_SECONDS = 10
# Photos tried before a whole folder is searched.
PILOT = 10
# Photos in a trial, and the least confidence it shows boxes at.
TRIAL = 12
TRIAL_FLOOR = 0.1


class NothingFoundError(RuntimeError):
    """The pilot photos got no box, so the rest weren't searched."""


def spread(count: int, of: int) -> list[int]:
    """`count` places evenly spread over a list this long."""
    return [int(i * of / count) for i in range(count)] if of > count else list(range(of))


def pilot_first(images: list) -> list:
    """The same photos, led by PILOT of them spread from start to end."""
    lead = spread(PILOT, len(images))
    rest = sorted(set(range(len(images))) - set(lead))
    return [images[i] for i in lead + rest]


def to_search(
    images: list[ImageRecord], by: Callable[[ImageRecord], str] = lambda _: ""
) -> list[ImageRecord]:
    """The photos nobody has touched, never searched ones first, without those
    already searched in just the way `by` gives."""
    waiting = [
        i
        for i in images
        if not i.done
        and not i.draft
        and all(b.suggested for b in i.boxes)
        and i.suggested_by != by(i)
    ]
    # Within those, the order a person labels in, where one has been worked out.
    return sorted(
        waiting,
        key=lambda i: (bool(i.suggested_by or i.boxes), i.priority is None, i.priority or 0),
    )


def _source(
    context: Context, project: Project, params: SuggestParams, registry, champion
) -> Source:
    hints = project.class_hints if params.hints is None else params.hints
    context.gpu.acquire(context.settings.infer_free_mib)
    if not champion:
        named = ByName(context.settings.finder, project.classes, hints, params.threshold)
        named.share = context.settings.clue_share
        return named
    from src.ml.detector import Detector

    fetched = registry.fetch(champion, context.settings.data_dir / "models")
    detector = Detector(fetched.checkpoint, fetched.classes, context.settings.data_dir)
    trained = Champion(
        champion.version, detector, fetched.thresholds, project.classes, hints, params.threshold
    )
    trained.share = context.settings.clue_share
    return trained


def trial(context: Context, source: Source, images: list[ImageRecord]) -> dict:
    """What `source` finds on a few photos, down to a low confidence, for a person
    to choose the thresholds and words by. Nothing is put on the photos."""
    # The same photos each time, so two tries can be compared; labelled ones only
    # when there are no others.
    images = [i for i in images if not i.done] or images
    images = [images[i] for i in spread(TRIAL, len(images))]
    photos = []
    for count, image in enumerate(images, start=1):
        try:
            path = folders.image_path(context.root, image.path)
            width, height = folders.image_size(path)
            found = source.candidates(path, TRIAL_FLOOR)
        except (OSError, folders.OutsideRoot) as error:
            print(f"skipped {image.path}: {error}")
            continue
        boxes = [
            b.model_dump(include={"class_name", "x", "y", "width", "height", "score"})
            for b in source.boxes(found)
        ]
        photos.append(
            {"position": image.position, "width": width, "height": height, "boxes": boxes}
        )
        context.say(f"tried {count} of {len(images)} images", count / len(images))
    return {
        "trial": photos,
        "model": source.label,
        "key": source.key,
        "floor": TRIAL_FLOOR,
        "thresholds": source.thresholds,
        "prompts": source.words,
    }


class _SuggestRun:
    """What searching and checking the photos of one suggest job share."""

    def __init__(
        self,
        context: Context,
        project_id: int,
        source: Source,
        champion: bool,
        looked: dict[int, Looked],
        unsettled: dict[int, list[str]],
    ) -> None:
        self.context, self.project_id = context, project_id
        self.source, self.champion = source, champion
        self.looked, self.unsettled = looked, unsettled

    def signature(self, image: ImageRecord) -> str:
        return self.source.signature_for(self.looked[image.id])


class _Searched(BaseModel):
    model_config = ConfigDict(frozen=True)

    images: int
    boxes: int
    # Why the search stopped early, if it did.
    gave_up: str | None = None


def _unsettled_labels(matcher: Matcher, images: list[ImageRecord]) -> dict[int, list[str]]:
    """Labels of finished photos that nothing settles: looked for there as well."""
    return {
        i.id: matcher.unsettled(i.labels, {b.class_name for b in i.boxes}, i.absent)
        for i in images
        if i.usable
    }


def _giving_up(searched: int, champion: bool) -> str:
    return (
        f"no box on any of {PILOT} photos spread across the folder, "
        f"so the other {searched - PILOT} weren't searched; "
    ) + (
        "the model may need more labelled photos"
        if champion
        else "try describing the classes by what you can see"
    )


def _suggestions(run: _SuggestRun, image: ImageRecord) -> list[Box] | None:
    """What to suggest on the photo, or None if it can't be read."""
    try:
        path = folders.image_path(run.context.root, image.path)
        return run.source.find(path, run.looked[image.id])
    except (OSError, folders.OutsideRoot) as error:
        print(f"skipped {image.path}: {error}")
        return None


def _put(run: _SuggestRun, image: ImageRecord, found: list[Box]) -> list[Box]:
    """Suggest the boxes; those put on the photo, none if a person got there first."""
    taken = run.context.api.suggest(run.project_id, image.position, found, run.signature(image))
    return found if taken else []


def _search(run: _SuggestRun, searching: list[ImageRecord], steps: int) -> _Searched:
    """Put suggestions on these photos, giving up if the first PILOT get none."""
    searched = len(searching)
    total = boxes = 0
    hit = False
    for count, image in enumerate(searching, start=1):
        if count == PILOT + 1 and not hit:
            gave_up = _giving_up(searched, run.champion)
            return _Searched(images=total, boxes=boxes, gave_up=gave_up)
        found = _suggestions(run, image)
        if found is None:
            continue
        hit = hit or bool(found)
        put = _put(run, image, found)
        total += bool(put)
        boxes += len(put)
        if count % 5 == 0 or count == searched:
            run.context.say(f"{count} of {searched} images", count / steps)
    return _Searched(images=total, boxes=boxes)


def _predicted(run: _SuggestRun, image: ImageRecord) -> list[tuple[Box, float]] | None:
    """What the model sees on a finished photo, less what is said not to be there;
    None if the photo can't be read."""
    try:
        path = folders.image_path(run.context.root, image.path)
        if run.champion:
            found = run.source.detector.find(path, SCORE_FLOOR)
        else:
            candidates = run.source.candidates(path, run.source.floor(run.unsettled[image.id]))
            found = [(suggestion(c), c.score) for c in candidates]
    except (OSError, folders.OutsideRoot) as error:
        print(f"skipped {image.path}: {error}")
        return None
    return [(box, score) for box, score in found if box.class_name not in image.absent]


def _score_boxes(run: _SuggestRun, image: ImageRecord, found: list[tuple[Box, float]]) -> None:
    """Give the champion's confidence to the boxes already on the photo."""
    predictions = [candidate(box, score) for box, score in found]
    scored = [
        b.model_copy(update={"score": confidence(candidate(b), predictions)}) for b in image.boxes
    ]
    if run.champion and scored:
        run.context.api.score(run.project_id, image.position, scored)


def _findings(
    run: _SuggestRun, image: ImageRecord, found: list[tuple[Box, float]]
) -> list[Finding]:
    """What the model says the photo's boxes don't have."""
    source = run.source
    # Not at a threshold given for this run: that is how many suggestions to make.
    doubted = doubts(image.boxes, found, source.usual) if run.champion else []
    rest = [n for n in run.unsettled[image.id] if n not in {d.class_name for d in doubted}]
    lower = {name: source.share * usual for name, usual in source.usual.items()}
    return doubted + unlabelled(image.boxes, found, rest, lower)


def _check(run: _SuggestRun, check: list[ImageRecord], searched: int, steps: int) -> int:
    """Look over the finished photos. How many findings."""
    findings = 0
    for count, image in enumerate(check, start=1):
        found = _predicted(run, image)
        if found is None:
            continue
        _score_boxes(run, image, found)
        doubted = _findings(run, image, found)
        by = "" if run.champion else run.signature(image)
        run.context.api.find(run.project_id, image.position, doubted, by)
        findings += len(doubted)
        if count % 10 == 0 or count == len(check):
            done = (searched + count) / steps
            run.context.say(f"checked {count} of {len(check)} labelled images", done)
    return findings


def _search_and_check(
    run: _SuggestRun, images: list[ImageRecord], check: list[ImageRecord], limit: int
) -> dict:
    if not run.champion:
        check = [i for i in check if i.suggested_by != run.signature(i)][:limit]
    waiting = to_search(images, run.signature)
    searching = pilot_first(waiting[:limit])
    # Suggesting and checking are one run as far as progress goes.
    searched = len(searching)
    steps = searched + len(check)
    done = _search(run, searching, steps)
    if done.gave_up and not check:
        raise NothingFoundError(done.gave_up)
    findings = _check(run, check, searched, steps)
    result = {
        "images": done.images,
        "boxes": done.boxes,
        "model": run.source.label,
        "searched": PILOT if done.gave_up else searched,
        "left": len(waiting) - (PILOT if done.gave_up else searched),
        "checked": len(check),
        "findings": findings,
    }
    return result | ({"stopped": done.gave_up} if done.gave_up else {})


def suggest(context: Context, params: SuggestParams) -> dict:
    from src.ml.registry import Registry

    project = context.api.project(params.project_id)
    images = context.api.images(params.project_id)
    if params.mode_only and project.mode.kind != ModeKind.ALL:
        images = [i for i in images if i.mode_rank is not None]
    registry = Registry(context.settings.tracking_uri)
    champion = registry.champion(params.project_id)
    matcher = Matcher(project.classes, project.class_hints, project.categories)
    looked = {i.id: matcher.looked_for(i) for i in images}
    unsettled = _unsettled_labels(matcher, images)
    # With a champion, people's own boxes get its confidence too, and it says what
    # they may have missed, also on photos said to have nothing.
    check = [i for i in images if i.usable and (champion or unsettled[i.id])]
    if not params.trial and not check and not to_search(images):
        return {"images": 0, "boxes": 0, "model": "none needed"}
    source = _source(context, project, params, registry, champion)
    if params.trial:
        return trial(context, source, images)
    run = _SuggestRun(context, params.project_id, source, bool(champion), looked, unsettled)
    return _search_and_check(run, images, check, params.limit)


@contextmanager
def _watching(context: Context, output: Path, epochs: int) -> Iterator[None]:
    """Report each epoch training finishes, from the metrics it writes."""
    from src.ml import detector

    finished = threading.Event()

    def watch() -> None:
        seen = 0
        while not finished.wait(EPOCH_POLL_SECONDS):
            try:
                done = len(detector.epoch_metrics(output))
                if done > seen:
                    seen = done
                    # The last few per cent are the scoring afterwards.
                    context.say(f"epoch {done} of {epochs} done", 0.95 * min(done / epochs, 1))
            except Exception as error:  # progress must never end a training run
                print(f"could not report progress: {error}", flush=True)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
    finally:
        finished.set()
        watcher.join()


def in_use(classes: list[str], thresholds: dict[str, float]) -> dict[str, float]:
    """The thresholds suggestions are made with, where a model has none for a class."""
    return {name: thresholds.get(name, CHAMPION_THRESHOLD) for name in classes}


def champion_on(context: Context, project_id: int, snapshot: dataset.Snapshot, registry) -> dict:
    """The champion's scores on this snapshot's test photos, which it can't have been
    trained on: a photo never changes split. Empty without a champion."""
    from src.ml import detector

    champion = registry.champion(project_id)
    if not champion or not snapshot.counts[dataset.Split.TEST]:
        return {}
    context.say(f"scoring the champion (version {champion.version}) on the same photos", 0.98)
    data = context.settings.data_dir
    fetched = registry.fetch(champion, data / "models")
    model = detector.Detector(fetched.checkpoint, fetched.classes, data)
    found = model.evaluate(
        snapshot.path / dataset.Split.TEST, in_use(snapshot.classes, fetched.thresholds)
    )
    return {"version": champion.version, **found.model_dump(mode="json")}


def _score_trained(
    model, snapshot: dataset.Snapshot
) -> tuple[dict, dict[str, float], dict[str, float]]:
    """The new model's evaluation, its figures and the thresholds to use with it."""
    evaluation: dict = {}
    final: dict[str, float] = {}
    # Chosen on the validation photos, and used on the test ones.
    thresholds: dict[str, float] = {}
    for split in (s for s in (dataset.Split.VALID, dataset.Split.TEST) if snapshot.counts[s]):
        used = in_use(snapshot.classes, thresholds) if split == dataset.Split.TEST else None
        result = model.evaluate(snapshot.path / split, used)
        thresholds = thresholds or (result.thresholds if used is None else {})
        final |= {f"{split}_map50_95": result.map50_95, f"{split}_map50": result.map50}
        if used is not None:
            evaluation["new"] = result.model_dump(mode="json")
    return evaluation, final, thresholds


def _compared(context: Context, project_id: int, snapshot: dataset.Snapshot, registry) -> dict:
    """The champion's scores, to set beside the new model's. Never fails the job."""
    try:
        if champion := champion_on(context, project_id, snapshot, registry):
            return {"champion": champion}
    except Exception as error:
        context.say(f"could not compare it with the champion: {error}")
    return {}


def train_and_register(
    context: Context, project_id: int, settings: TrainParams, snapshot: dataset.Snapshot
) -> dict:
    """Train on the GPU (already acquired), score, and register a new version."""
    from src.ml import detector
    from src.ml.registry import Registry

    data = context.settings.data_dir
    registry = Registry(context.settings.tracking_uri)  # fail now, not after training
    output = data / "runs" / str(context.job.id)
    counts = ", ".join(f"{count} {split}" for split, count in snapshot.counts.items())
    context.say(f"training on snapshot {snapshot.hash}: {counts} photos")
    with _watching(context, output, settings.epochs):
        best = detector.train(snapshot.path, output, settings, data)

    context.say("scoring", 0.95)
    model = detector.Detector(best, snapshot.classes, data)
    evaluation, final, thresholds = _score_trained(model, snapshot)

    logged = {**settings.model_dump(mode="json"), "dataset_hash": snapshot.hash}
    version = registry.record(
        project_id,
        snapshot.classes,
        logged,
        detector.epoch_metrics(output),
        final,
        best,
        thresholds,
    )
    # The new model is safe by now, whatever becomes of the comparison.
    del model
    evaluation |= _compared(context, project_id, snapshot, registry)
    # MLflow has the checkpoint now; training leaves several GB behind.
    for checkpoint in [*output.glob("*.pth"), *output.glob("*.ckpt")]:
        checkpoint.unlink()
    return {
        "version": version.version,
        "run_id": version.run_id,
        "dataset": snapshot.hash,
        **final,
        "evaluation": evaluation,
    }


def take_snapshot(context: Context, project_id: int) -> dataset.Snapshot:
    project = context.api.project(project_id)
    images = context.api.images(project_id)
    if left_out := sum(bool(i.read_error) for i in images):
        context.say(f"{left_out} labelled photos left out: their boxes' files can't be read")
    return dataset.snapshot(
        context.root, context.settings.data_dir, project_id, project.classes, images
    )


def train(context: Context, params: TrainJob) -> dict:
    snapshot = take_snapshot(context, params.project_id)
    context.gpu.acquire(context.settings.train_free_mib)
    return train_and_register(context, params.project_id, params.settings, snapshot)


def promote(context: Context, params: PromoteParams) -> dict:
    from src.ml.registry import Registry

    Registry(context.settings.tracking_uri).promote(params.project_id, params.version)
    return {"champion": params.version}


def tune(context: Context, params: BaseModel) -> dict:
    from src.ml.tune.agent import tune as run_tune

    return run_tune(context, params)


def _champion_doubts(
    context: Context, source: Source, paths: list[str], share: float
) -> dict[str, float]:
    """How unsure the champion is of each photo it can read. `share` of the job's
    progress is done already."""
    from src.ml.priority import doubt

    doubts = {}
    for count, path in enumerate(paths, start=1):
        try:
            found = source.detector.find(folders.image_path(context.root, path), SCORE_FLOOR)
            doubts[path] = doubt(found, source.usual)
        except (OSError, folders.OutsideRoot) as error:
            print(f"skipped {path}: {error}")
        if count % 10 == 0 or count == len(paths):
            done = share + (1 - share) * count / len(paths)
            context.say(f"asked the champion about {count} of {len(paths)} images", done)
    return doubts


def prioritise(context: Context, params: PrioritiseParams) -> dict:
    """Order the unlabelled photos by how much labelling each would teach a model."""
    from src.ml.priority import order
    from src.ml.registry import Registry
    from src.ml.similar import Cache, by_path, vectors

    project = context.api.project(params.project_id)
    images = context.api.images(params.project_id)
    waiting = {i.path: i for i in images if not i.done}
    if not waiting:
        return {"ordered": 0, "by": "every photo is labelled"}
    registry = Registry(context.settings.tracking_uri)
    champion = registry.champion(params.project_id)
    context.gpu.acquire(context.settings.infer_free_mib)

    embedder = vision.embedder(context.settings.embedder)
    # Two halves of the work when there is a champion to ask as well.
    share = 0.5 if champion else 1.0

    def looked(done: int, of: int) -> None:
        context.say(f"looked at {done} of {of} images", share * done / of)

    paths = [i.path for i in images]
    cache = Cache(context.root, embedder.key)
    seen = vectors(context.root, paths, cache, by_path(embedder.embed), looked)
    doubts = None
    if champion:
        source = _source(context, project, SuggestParams(project_id=project.id), registry, champion)
        doubts = _champion_doubts(context, source, list(waiting), share)
    ordered = order(
        {path: seen[path] for path in waiting if path in seen},
        [vector for path, vector in seen.items() if path not in waiting],
        doubts,
    )
    # One that couldn't be read comes last.
    ordered += [path for path in waiting if path not in seen]
    context.api.prioritise(params.project_id, [waiting[path].position for path in ordered])
    by = "how different they are from the labelled ones"
    if champion:
        by = f"how unsure the champion (version {champion.version}) is, then {by}"
    return {"ordered": len(ordered), "by": by}


HANDLERS = {
    JobKind.PRIORITISE: prioritise,
    JobKind.SIMILAR: similar,
    JobKind.SUGGEST: suggest,
    JobKind.TRAIN: train,
    JobKind.TUNE: tune,
    JobKind.PROMOTE: promote,
}


def run(context: Context) -> dict:
    params = JOB_PARAMS[context.job.kind].model_validate(context.job.params)
    with context.gpu.exclusive():
        return HANDLERS[context.job.kind](context, params)

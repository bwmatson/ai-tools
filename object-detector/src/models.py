from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Place(BaseModel):
    """A class at a rectangle in image pixels, from the top-left corner."""

    model_config = ConfigDict(frozen=True)

    class_name: str
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)

    def overlap(self, other: "Place") -> float:
        """Intersection over union."""
        across = min(self.x + self.width, other.x + other.width) - max(self.x, other.x)
        down = min(self.y + self.height, other.y + other.height) - max(self.y, other.y)
        shared = max(across, 0) * max(down, 0)
        return shared / (self.width * self.height + other.width * other.height - shared)


class Box(Place):
    # Proposed by a model and not yet accepted by a person.
    suggested: bool = False
    # How sure the model is of this box, when one has looked at it.
    score: float | None = Field(default=None, ge=0, le=1)
    # A person has looked at it despite a low score.
    reviewed: bool = False
    # Under the usual confidence, and suggested because the photo's labels name it.
    from_label: bool = False


class FindingKind(StrEnum):
    MISSING = "missing"  # nothing is boxed there
    WRONG_CLASS = "wrong_class"  # it is boxed as something else


class Finding(Place):
    """Where the champion is sure of something a person's labels don't have."""

    # Given by the database.
    id: int | None = None
    kind: FindingKind
    score: float = Field(ge=0, le=1)

    def settled(self, boxes: list[Box]) -> bool:
        """Do the photo's boxes now have it?"""
        there = [b for b in boxes if b.overlap(self) >= 0.5]
        if self.kind == FindingKind.MISSING:
            return bool(there)
        # The box in doubt was given this class, or removed.
        return not there or any(b.class_name == self.class_name for b in there)


class Priorities(BaseModel):
    """Photos by position, the first to label first; the others get no place."""

    positions: list[int]


class Findings(BaseModel):
    findings: list[Finding]
    # What looked for them, so that it needn't again (as `Suggestions.by`).
    by: str = ""


def _clean_classes(classes: list[str]) -> list[str]:
    cleaned = list(dict.fromkeys(c.strip() for c in classes if c.strip()))
    if not cleaned:
        raise ValueError("give at least one class")
    return cleaned


class DatasetFormat(StrEnum):
    COCO = "coco"
    YOLO = "yolo"


class DatasetPlace(BaseModel):
    """Folders relative to the images root."""

    model_config = ConfigDict(frozen=True)

    # Where the files go.
    base: str
    # What photos' names in them are relative to.
    photos: str


class SaveTo(BaseModel):
    """Where boxes are kept. The files are written by the worker."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Confirmed boxes too: drafts and suggestions always are.
    db: bool = False
    coco: bool = True
    yolo: bool = True

    @model_validator(mode="after")
    def _somewhere(self) -> "SaveTo":
        if not (self.db or self.coco or self.yolo):
            raise ValueError("boxes have to be saved somewhere: tick at least one")
        return self

    @property
    def main(self) -> DatasetFormat | None:
        """The format boxes are read from when only files have them. COCO is exact."""
        return next(iter(self.formats), None)

    @property
    def formats(self) -> list[DatasetFormat]:
        return [f for f in DatasetFormat if getattr(self, f.value)]


class Saving(BaseModel):
    """A project's choice, with what its files need to stay the same."""

    model_config = ConfigDict(frozen=True)

    to: SaveTo = SaveTo(db=True, coco=False, yolo=False)
    place: DatasetPlace | None = None
    # Formats it has had files in: those there are its own.
    made: list[DatasetFormat] = []
    # YOLO's class numbers. A class is only ever added, at the end, so files
    # written before still mean the same.
    names: list[str] = []

    def naming(self, classes: list[str]) -> "Saving":
        new = [name for name in classes if name not in self.names]
        return self.model_copy(update={"names": [*self.names, *new]})


class FileState(StrEnum):
    CONFIRMED = "confirmed"
    DRAFT = "draft"
    NONE = "none"  # nothing of a person's is on it


class FileItem(BaseModel):
    """One photo to bring up to date in the files."""

    image_id: int
    revision: int
    file_name: str
    width: int
    height: int
    state: FileState
    boxes: list[Place]
    # Its image-level labels, as `labels.entries`.
    labels: list[dict[str, str]] = []
    # Why it can't be in the files at all.
    problem: str | None = None
    # Another photo YOLO would give the same file.
    shares_name_with: str | None = None


class FileWork(BaseModel):
    project_id: int
    place: DatasetPlace
    formats: list[DatasetFormat]
    names: list[str]
    items: list[FileItem]


class FileReport(BaseModel):
    """How writing one photo went."""

    image_id: int
    revision: int
    # Not when it is worth trying again.
    written: bool
    error: str | None = None


class ModeKind(StrEnum):
    """Which of a project's photos to work through."""

    ALL = "all"
    LABEL = "label"  # those carrying a label
    SIMILAR = "similar"  # what a search found, best first
    REVIEW = "review"  # those with a box or a finding in doubt
    MISSING = "missing"  # those with a label that has no box


class Mode(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: ModeKind = ModeKind.ALL
    # Photos carrying any of `labels`, read from `sources` (all when empty).
    labels: list[str] = []
    sources: list[str] = []
    # What was searched for, to show again.
    words: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def labels_to_go_by(self) -> "Mode":
        if self.kind == ModeKind.LABEL and not self.labels:
            raise ValueError("give at least one label")
        return self


class NewMode(Mode):
    # The photos a search found, best first. Kept as each photo's place.
    paths: list[str] = []


class CategoryUse(StrEnum):
    """What a project does with the labels of one category."""

    BOX = "box"  # clues to what to box
    CONTEXT = "context"  # kept and shown, but says nothing of boxes
    IGNORE = "ignore"


class Categories(BaseModel):
    """By category, what was chosen for it; one left out does the usual."""

    categories: dict[str, CategoryUse]


class NewProject(BaseModel):
    """Every photo in a folder, subfolders included."""

    # A field this no longer has would be ignored, and give other photos than asked for.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    folder: str = ""
    classes: list[str]
    save_to: SaveTo = SaveTo()
    categories: dict[str, CategoryUse] = {}

    _classes = field_validator("classes")(_clean_classes)


class ClassHint(BaseModel):
    """How to look for a class before, or with, a trained model."""

    model_config = ConfigDict(frozen=True)

    # Words describing it; its name when empty.
    prompt: str = Field(default="", max_length=200)
    # The least confidence to suggest a box at, by whose confidence it is: a finder
    # or a version of the champion. Theirs don't compare.
    thresholds: dict[str, Annotated[float, Field(gt=0, lt=1)]] = {}
    # Other names photos' labels have for it.
    aliases: list[Annotated[str, Field(min_length=1, max_length=200)]] = []

    @field_validator("prompt")
    @classmethod
    def _tidy(cls, prompt: str) -> str:
        return " ".join(prompt.split())


class Clue(BaseModel):
    """What image-level labels say may be on a photo."""

    # None when no class goes by that name.
    class_name: str | None
    labels: list[str]
    sources: list[str]


class Clues(BaseModel):
    """What a person knows of a photo beside its boxes, by class name."""

    # Not there, whatever the labels say.
    absent: list[str]
    # There somewhere, though no label says so.
    added: list[str]


class Hints(BaseModel):
    """By class name; a class left out has none."""

    hints: dict[str, ClassHint]


class Classes(BaseModel):
    classes: list[str]

    _classes = field_validator("classes")(_clean_classes)


class Project(BaseModel):
    id: int
    name: str
    folder: str
    classes: list[str]
    images: int
    done: int
    # Boxes of each class on labelled photos: what a training run learns from.
    class_boxes: dict[str, int] = {}
    # Boxes the model is unsure of that no person has looked at since, and what it
    # is sure of that isn't labelled.
    to_review: int = 0
    class_hints: dict[str, ClassHint] = {}
    categories: dict[str, CategoryUse] = {}
    # Unlabelled photos no model has looked for boxes on.
    unsearched: int = 0
    # Unlabelled photos with a place in the order to label them in.
    prioritised: int = 0
    saving: Saving = Saving()
    # Photos with boxes a person has yet to confirm.
    drafts: int = 0
    # Confirmed photos whose boxes are only in files.
    in_files: int = 0
    mode: Mode = Mode()
    # Photos in the mode, and how many of them are labelled.
    mode_images: int = 0
    mode_done: int = 0


class Refreshed(BaseModel):
    """What reading a project's folder again found."""

    project: Project
    added: int
    # In the project, but no longer in the folder. They are kept.
    missing: int
    unreadable: int


class Around(BaseModel):
    """Where a photo is in the project's mode. For one that isn't in it, `place` is
    none and `next` is the mode's first."""

    place: int | None
    previous: int | None
    next: int | None


class ImageRecord(BaseModel):
    id: int
    position: int
    path: str
    width: int | None = None
    height: int | None = None
    # A person confirmed its boxes. Only such photos are trained on and exported.
    done: bool = False
    # A person changed its boxes and hasn't confirmed them.
    draft: bool = False
    # It was confirmed at some time, so there may be a confirmed version in files.
    confirmed: bool = False
    # Goes up with every change by a person; `written` is the last one in files.
    revision: int = 0
    written: int = 0
    write_error: str | None = None
    # The format its boxes are kept in, when the database doesn't have them.
    kept_in: DatasetFormat | None = None
    # Why they couldn't be read: `boxes` is empty then, but not for having no objects.
    read_error: str | None = None
    boxes: list[Box] = []
    # What last looked for boxes to suggest here, and how; also when it found none.
    suggested_by: str | None = None
    # Its place in the order to label photos in, when one has been worked out.
    priority: int | None = None
    # Those a person has yet to look at.
    findings: list[Finding] = []
    # What the files beside it say is on it: {label: the sources that give it}.
    labels: dict[str, list[str]] = {}
    # What those say, by class. Only on a photo asked for by itself.
    clues: list[Clue] = []
    # Its labels that say something of the whole photo. Likewise only then.
    context: list[str] = []
    # Classes a person said aren't there.
    absent: list[str] = []
    # Its place in the project's mode, unless that is every photo.
    mode_rank: int | None = None

    @property
    def usable(self) -> bool:
        """Labelled, with boxes that could be read: to train on and export."""
        return self.done and not self.read_error


class Unread(BaseModel):
    """A photo whose boxes couldn't be read from its file."""

    position: int
    path: str
    error: str


class Saved(BaseModel):
    """A project after changing where it saves, and what was read from its files."""

    project: Project
    created: int = 0  # photos whose boxes the database didn't have
    updated: int = 0  # photos whose boxes were changed in the files since
    unread: list[Unread] = []
    # Classes to add before some of those can be read.
    classes: list[str] = []


class Annotations(BaseModel):
    boxes: list[Box]
    # The person confirms them; otherwise they are a draft.
    done: bool


class Suggestions(BaseModel):
    boxes: list[Box]
    # What made them; see ImageRecord.suggested_by.
    by: str | None = None


class JobKind(StrEnum):
    SIMILAR = "similar"
    SUGGEST = "suggest"
    TRAIN = "train"
    TUNE = "tune"
    PROMOTE = "promote"
    PRIORITISE = "prioritise"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"  # a person stopped it


class Backend(StrEnum):
    """Who writes AIDE's training scripts."""

    CLAUDE = "claude"
    LOCAL = "local"
    MODAL = "modal"


class Finder(StrEnum):
    """What looks for a class by its name, before there is a trained model."""

    OWLV2 = "owlv2"
    SAM3 = "sam3"


class Embedder(StrEnum):
    """What turns a picture into numbers that say what it looks like."""

    DINOV2 = "dinov2"
    DINOV3 = "dinov3"


class Matcher(StrEnum):
    """What tells how well words fit a picture."""

    SIGLIP2 = "siglip2"


class Proposer(StrEnum):
    """What finds the parts of a photo that look like things."""

    OWLV2 = "owlv2"


class Variant(StrEnum):
    NANO = "nano"
    SMALL = "small"
    MEDIUM = "medium"


class TrainParams(BaseModel):
    """The settings a person or AIDE may change; nothing else about training is open."""

    model_config = ConfigDict(extra="forbid")

    variant: Variant = Variant.MEDIUM
    epochs: int = Field(default=30, ge=1, le=300)
    batch_size: int = Field(default=4, ge=1, le=32)
    grad_accum_steps: int = Field(default=4, ge=1, le=32)
    lr: float = Field(default=1e-4, gt=0, le=1e-2)
    lr_encoder: float = Field(default=1.5e-4, gt=0, le=1e-2)
    weight_decay: float = Field(default=1e-4, ge=0, le=1e-1)


class SimilarParams(BaseModel):
    """What to look for: photos like the examples, photos matching `text`, or
    both. With both, each result says where it came in each ranking."""

    folder: str = Field(min_length=1)
    examples: list[str] = Field(default=[], max_length=50)
    text: str = Field(default="", max_length=200)
    limit: int = Field(default=200, ge=1, le=2000)
    # Only boxes of these classes are searched for; all of them when empty.
    classes: list[str] = []
    # Filled in by the app from the boxes on the examples: x, y, width, height.
    example_boxes: dict[str, list[tuple[float, float, float, float]]] = {}

    @model_validator(mode="after")
    def something_to_search_for(self) -> "SimilarParams":
        if not self.examples and not self.text.strip():
            raise ValueError("give examples, text or both")
        return self


class SuggestParams(BaseModel):
    project_id: int
    limit: int = Field(default=100, ge=1, le=5000)
    # For every class, over the thresholds the project or the model has.
    threshold: float | None = Field(default=None, gt=0, lt=1)
    # Only the photos in the project's mode, not all of them.
    mode_only: bool = False
    # Look at a few photos and put what is found in the job's result, not on them.
    trial: bool = False
    # Used instead of the project's own.
    hints: dict[str, ClassHint] | None = None


class TrainJob(BaseModel):
    project_id: int
    settings: TrainParams = TrainParams()


class TuneParams(BaseModel):
    project_id: int
    backend: Backend = Backend.CLAUDE
    steps: int = Field(default=4, ge=1, le=30)
    # The longest one trial may run.
    timeout_minutes: int = Field(default=60, ge=5, le=600)


class PromoteParams(BaseModel):
    project_id: int
    version: str = Field(min_length=1)


class PrioritiseParams(BaseModel):
    project_id: int


JOB_PARAMS: dict[JobKind, type[BaseModel]] = {
    JobKind.SIMILAR: SimilarParams,
    JobKind.SUGGEST: SuggestParams,
    JobKind.TRAIN: TrainJob,
    JobKind.TUNE: TuneParams,
    JobKind.PROMOTE: PromoteParams,
    JobKind.PRIORITISE: PrioritiseParams,
}


class NewJob(BaseModel):
    kind: JobKind
    params: dict


# The most of a job's history that is kept.
HISTORY_KEPT = 500


class JobEvent(BaseModel):
    at: datetime
    message: str
    progress: float | None = None


class JobUpdate(BaseModel):
    status: JobStatus | None = None
    message: str | None = None
    result: dict | None = None
    # With a status of queued: not to be run again before this long.
    retry_after_seconds: int | None = Field(default=None, ge=1)
    # How much of the job is done, when it can tell.
    progress: float | None = Field(default=None, ge=0, le=1)


class Due(BaseModel):
    """How many queued jobs may run now."""

    due: int


# A box scored below this is worth a second look.
REVIEW_BELOW = 0.5


def same_box(a: Box, b: Box) -> bool:
    """The same class in the same place, give or take the web app's rounding."""
    return a.class_name == b.class_name and all(
        abs(getattr(a, side) - getattr(b, side)) <= 1.5 for side in ("x", "y", "width", "height")
    )


class Worker(BaseModel):
    """Whether anything is there to run queued jobs."""

    running: bool


class Job(BaseModel):
    id: int
    kind: JobKind
    params: dict
    status: JobStatus
    message: str = ""
    result: dict | None = None
    created_at: datetime
    # A job put back to wait for the GPU.
    not_before: datetime | None = None
    progress: float | None = None
    # Left out of the list of jobs.
    history: list[JobEvent] = []

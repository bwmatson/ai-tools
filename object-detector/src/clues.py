"""What a photo's image-level labels say may be on it. They are clues: one can be
wrong, and one can be missing."""

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from src import labels as naming
from src.models import CategoryUse, ClassHint, Clue, ImageRecord

# The source of a label a person added in the labeller.
ADDED_HERE = "added here"


def added_in(labels: dict[str, list[str]]) -> list[str]:
    """The labels a person added."""
    return [label for label, sources in labels.items() if ADDED_HERE in sources]


def with_added(labels: dict[str, list[str]], added: list[str]) -> dict[str, list[str]]:
    """The labels from files, with just these added by a person."""
    found = {label: [s for s in sources if s != ADDED_HERE] for label, sources in labels.items()}
    for label in added:
        found[label] = [*found.get(label, []), ADDED_HERE]
    return {label: sources for label, sources in found.items() if sources}


def _key(name: str) -> str:
    """Labels and classes are the same name whatever their case, spaces, - and _."""
    return "".join(c for c in name.casefold() if c not in " -_") or name


class Looked(BaseModel):
    """By class name: what to look harder for on a photo, and what not to suggest."""

    model_config = ConfigDict(frozen=True)

    wanted: list[str] = []
    absent: list[str] = []


class Matcher:
    """Which class a label means, by its name or by another name given for it."""

    def __init__(
        self,
        classes: list[str],
        hints: dict[str, ClassHint],
        categories: dict[str, CategoryUse] | None = None,
    ) -> None:
        self._categories = categories or {}
        self._classes: dict[str, str] = {}
        for name in classes:
            self._classes.setdefault(_key(name), name)
        # A class's own name comes before another's other name.
        for name in classes:
            for alias in hints.get(name, ClassHint()).aliases:
                self._classes.setdefault(_key(naming.split(alias)[1]), name)

    def class_of(self, label: str) -> str | None:
        return self._classes.get(_key(naming.split(label)[1]))

    def _use(self, label: str) -> CategoryUse:
        return naming.use_of(naming.split(label)[0], self._categories)

    def _boxable(self, labels: Iterable[str]) -> list[str]:
        return [label for label in labels if self._use(label) == CategoryUse.BOX]

    def context(self, labels: Iterable[str]) -> list[str]:
        """The labels that say something of the whole photo."""
        return sorted(label for label in labels if self._use(label) == CategoryUse.CONTEXT)

    def clues(self, labels: dict[str, list[str]]) -> list[Clue]:
        """One for each class the labels name, then one for each label that is no class."""
        named: dict[str, Clue] = {}
        others = []
        for label in sorted(self._boxable(labels)):
            sources = labels[label]
            name = self.class_of(label)
            if name is None:
                others.append(Clue(class_name=None, labels=[label], sources=sources))
                continue
            before = named.get(name, Clue(class_name=name, labels=[], sources=[]))
            named[name] = Clue(
                class_name=name,
                labels=[*before.labels, label],
                sources=sorted({*before.sources, *sources}),
            )
        return [*named.values(), *others]

    def looked_for(self, image: ImageRecord) -> "Looked":
        """What the photo's labels, and what a person said of it, ask of a search."""
        named = {self.class_of(label) for label in self._boxable(image.labels)} - {None}
        return Looked(wanted=sorted(named - set(image.absent)), absent=sorted(image.absent))

    def unsettled(
        self, labels: dict[str, list[str]], boxed: Iterable[str], absent: Iterable[str]
    ) -> list[str]:
        """The classes the labels name that have no box, and that nobody has said
        aren't there."""
        named = {self.class_of(label) for label in self._boxable(labels)} - {None}
        return sorted(named - set(boxed) - set(absent))

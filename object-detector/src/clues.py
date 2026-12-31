"""What a photo's image-level labels say may be on it. They are clues: one can be
wrong, and one can be missing."""

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from src.models import ClassHint, Clue, ImageRecord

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

    def __init__(self, classes: list[str], hints: dict[str, ClassHint]) -> None:
        self._classes: dict[str, str] = {}
        for name in classes:
            self._classes.setdefault(_key(name), name)
        # A class's own name comes before another's other name.
        for name in classes:
            for alias in hints.get(name, ClassHint()).aliases:
                self._classes.setdefault(_key(alias), name)

    def class_of(self, label: str) -> str | None:
        return self._classes.get(_key(label))

    def clues(self, labels: dict[str, list[str]]) -> list[Clue]:
        """One for each class the labels name, then one for each label that is no class."""
        named: dict[str, Clue] = {}
        others = []
        for label, sources in sorted(labels.items()):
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
        named = {self.class_of(label) for label in image.labels} - {None}
        return Looked(wanted=sorted(named - set(image.absent)), absent=sorted(image.absent))

    def unsettled(
        self, labels: dict[str, list[str]], boxed: Iterable[str], absent: Iterable[str]
    ) -> list[str]:
        """The classes the labels name that have no box, and that nobody has said
        aren't there."""
        named = {self.class_of(label) for label in labels} - {None}
        return sorted(named - set(boxed) - set(absent))

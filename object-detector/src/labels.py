"""An image-level label: `category:name`, or a bare name."""

import re
from collections.abc import Iterable

from src.models import CategoryUse

# Categories that say something of the whole photo, never of a thing to box.
CONTEXT_BY_DEFAULT = ("meta", "source")
# A folder named for one label: `category-name`, with `_` for spaces in each.
_FOLDER = re.compile(r"([^-:]+)-([^-:]+)")
_NUMBER = re.compile(r"[\d_ ]+")


def split(label: str) -> tuple[str, str]:
    """(category, name); no category for a bare label or an address."""
    category, colon, name = label.strip().partition(":")
    category, name = category.strip(), name.strip()
    if colon and category and name and not name.startswith("//"):
        return category, name
    return "", label.strip()


def joined(category: str, name: str) -> str:
    return f"{category}:{name}" if category else name


def of_folder(folder: str) -> str | None:
    """The label a folder is named for, if it is. Not a date or a range of numbers."""
    found = _FOLDER.fullmatch(folder)
    if not found:
        return None
    category, name = (part.strip() for part in found.groups())
    if not category or not name or _NUMBER.fullmatch(category):
        return None
    return joined(category, name)


def use_of(category: str, chosen: dict[str, CategoryUse]) -> CategoryUse:
    """What a project does with a category: as chosen, whatever its case."""
    key = category.casefold()
    for name, use in chosen.items():
        if name.casefold() == key:
            return use
    return CategoryUse.CONTEXT if key in CONTEXT_BY_DEFAULT else CategoryUse.BOX


def entries(found: Iterable[str]) -> list[dict[str, str]]:
    """The labels as an export holds them."""
    return [{"category": c, "label": n} for c, n in (split(label) for label in found)]

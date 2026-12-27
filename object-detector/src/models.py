from pydantic import BaseModel, ConfigDict, Field, field_validator


class Box(BaseModel):
    """A rectangle in image pixels, from the top-left corner."""

    model_config = ConfigDict(frozen=True)

    class_name: str
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)


def _clean_classes(classes: list[str]) -> list[str]:
    cleaned = list(dict.fromkeys(c.strip() for c in classes if c.strip()))
    if not cleaned:
        raise ValueError("give at least one class")
    return cleaned


class LabelFilter(BaseModel):
    """Keep images carrying any of `labels`, read from `sources` (all when empty)."""

    model_config = ConfigDict(frozen=True)

    labels: list[str] = Field(min_length=1)
    sources: list[str] = []


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    folder: str = ""
    classes: list[str]
    filter: LabelFilter | None = None

    _classes = field_validator("classes")(_clean_classes)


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


class ImageRecord(BaseModel):
    id: int
    position: int
    path: str
    width: int | None = None
    height: int | None = None
    done: bool = False
    boxes: list[Box] = []


class Annotations(BaseModel):
    boxes: list[Box]
    done: bool

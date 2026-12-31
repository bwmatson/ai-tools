"""The database's tables, as SQLAlchemy maps them. Alembic (src/migrations) builds them."""

from datetime import datetime

from sqlalchemy import (
    ARRAY,
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Double,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# The variants are for the unit tests, which run these on SQLite.
Key = BigInteger().with_variant(Integer, "sqlite")
TextList = ARRAY(Text).with_variant(JSON, "sqlite")
Document = JSONB().with_variant(JSON, "sqlite")


class Base(DeclarativeBase):
    pass


class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Key, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    folder: Mapped[str] = mapped_column(Text)
    classes: Mapped[list[str]] = mapped_column(TextList)
    class_hints: Mapped[dict] = mapped_column(Document, server_default=text("'{}'"))
    # Where its boxes are saved (`models.Saving`); only in the database when empty.
    saving: Mapped[dict] = mapped_column(Document, server_default=text("'{}'"))
    mode: Mapped[dict] = mapped_column(Document, server_default=text("'{}'"))
    # What each category of image-level label does, where not the usual.
    categories: Mapped[dict] = mapped_column(Document, server_default=text("'{}'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ImageRow(Base):
    __tablename__ = "images"
    __table_args__ = (UniqueConstraint("project_id", "position"),)

    id: Mapped[int] = mapped_column(Key, Identity(always=True), primary_key=True)
    project_id: Mapped[int] = mapped_column(Key, ForeignKey("projects.id", ondelete="CASCADE"))
    position: Mapped[int]
    path: Mapped[str] = mapped_column(Text)
    width: Mapped[int | None]
    height: Mapped[int | None]
    done: Mapped[bool] = mapped_column(Boolean, server_default=false())
    draft: Mapped[bool] = mapped_column(Boolean, server_default=false())
    confirmed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    revision: Mapped[int] = mapped_column(server_default=text("0"))
    written: Mapped[int] = mapped_column(server_default=text("0"))
    write_error: Mapped[str | None] = mapped_column(Text)
    # The format of the files that have its boxes, and how many there are of each
    # class, when the database doesn't have them.
    kept_in: Mapped[str | None] = mapped_column(Text)
    absent: Mapped[list] = mapped_column(Document, server_default=text("'[]'"))
    class_counts: Mapped[dict | None] = mapped_column(Document)
    suggested_by: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int | None]
    # {label: the sources that give it}, from the files beside the photo.
    labels: Mapped[dict] = mapped_column(Document, server_default=text("'{}'"))
    # Its place in the project's mode; none when it isn't in it.
    mode_rank: Mapped[int | None]


class BoxRow(Base):
    __tablename__ = "boxes"
    __table_args__ = (Index("boxes_image", "image_id"),)

    id: Mapped[int] = mapped_column(Key, Identity(always=True), primary_key=True)
    image_id: Mapped[int] = mapped_column(Key, ForeignKey("images.id", ondelete="CASCADE"))
    class_name: Mapped[str] = mapped_column(Text)
    x: Mapped[float] = mapped_column(Double)
    y: Mapped[float] = mapped_column(Double)
    width: Mapped[float] = mapped_column(Double)
    height: Mapped[float] = mapped_column(Double)
    suggested: Mapped[bool] = mapped_column(Boolean, server_default=false())
    score: Mapped[float | None] = mapped_column(Double)
    reviewed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    from_label: Mapped[bool] = mapped_column(Boolean, server_default=false())


class FindingRow(Base):
    __tablename__ = "findings"
    __table_args__ = (Index("findings_image", "image_id"),)

    id: Mapped[int] = mapped_column(Key, Identity(always=True), primary_key=True)
    image_id: Mapped[int] = mapped_column(Key, ForeignKey("images.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    class_name: Mapped[str] = mapped_column(Text)
    x: Mapped[float] = mapped_column(Double)
    y: Mapped[float] = mapped_column(Double)
    width: Mapped[float] = mapped_column(Double)
    height: Mapped[float] = mapped_column(Double)
    score: Mapped[float] = mapped_column(Double)
    # A person looked and disagreed; kept so that it isn't found again.
    dismissed: Mapped[bool] = mapped_column(Boolean, server_default=false())


class JobRow(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Key, Identity(always=True), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(Document)
    status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"))
    message: Mapped[str] = mapped_column(Text, server_default=text("''"))
    result: Mapped[dict | None] = mapped_column(Document)
    progress: Mapped[float | None] = mapped_column(Double)
    history: Mapped[list] = mapped_column(Document, server_default=text("'[]'"))
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

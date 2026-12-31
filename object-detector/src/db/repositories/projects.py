"""Projects, with their counts of photos."""

from collections import Counter

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.tables import BoxRow, FindingRow, ImageRow, ProjectRow
from src.models import (
    REVIEW_BELOW,
    CategoryUse,
    ClassHint,
    Mode,
    ModeKind,
    Project,
    Saving,
)

COUNTED = (
    select(
        ProjectRow.id,
        ProjectRow.name,
        ProjectRow.folder,
        ProjectRow.classes,
        ProjectRow.class_hints,
        ProjectRow.categories,
        ProjectRow.mode,
        ProjectRow.saving,
        func.count(ImageRow.id).filter(ImageRow.draft).label("drafts"),
        func.count(ImageRow.kept_in).label("in_files"),
        func.count(ImageRow.id).label("images"),
        func.count(ImageRow.id).filter(ImageRow.done).label("done"),
        func.count(ImageRow.priority).filter(~ImageRow.done).label("prioritised"),
        func.count(ImageRow.mode_rank).label("mode_images"),
        func.count(ImageRow.mode_rank).filter(ImageRow.done).label("mode_done"),
    )
    .outerjoin(ImageRow, ImageRow.project_id == ProjectRow.id)
    .group_by(ProjectRow.id)
)
# A photo with suggestions from before `suggested_by` was kept has been looked at.
UNSEARCHED = (
    ~ImageRow.done,
    ImageRow.suggested_by.is_(None),
    ImageRow.id.not_in(select(BoxRow.image_id)),
)


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def all(self) -> list[Project]:
        newest = COUNTED.order_by(ProjectRow.created_at.desc(), ProjectRow.id.desc())
        rows = await self._session.execute(newest)
        projects = [Project.model_validate(row._asdict()) for row in rows]
        return await self._with_boxes(projects)

    async def get(self, project_id: int) -> Project | None:
        rows = await self._session.execute(COUNTED.where(ProjectRow.id == project_id))
        row = rows.first()
        if not row:
            return None
        return (await self._with_boxes([Project.model_validate(row._asdict())]))[0]

    async def _with_boxes(self, projects: list[Project]) -> list[Project]:
        counts = (
            select(ImageRow.project_id, BoxRow.class_name, func.count())
            .join(BoxRow, BoxRow.image_id == ImageRow.id)
            .where(ImageRow.done, ImageRow.project_id.in_([p.id for p in projects]))
            .group_by(ImageRow.project_id, BoxRow.class_name)
        )
        found: dict[int, dict[str, int]] = {p.id: {} for p in projects}
        for project_id, class_name, number in await self._session.execute(counts):
            found[project_id][class_name] = number
        kept = select(ImageRow.project_id, ImageRow.class_counts).where(
            ImageRow.kept_in.is_not(None), ImageRow.project_id.in_(found.keys())
        )
        for project_id, in_files in await self._session.execute(kept):
            for class_name, number in in_files.items():
                found[project_id][class_name] = found[project_id].get(class_name, 0) + number
        unsure = (
            select(ImageRow.project_id, func.count())
            .join(BoxRow, BoxRow.image_id == ImageRow.id)
            .where(
                BoxRow.score < REVIEW_BELOW,
                ~BoxRow.suggested,
                ~BoxRow.reviewed,
                ImageRow.project_id.in_(found.keys()),
            )
            .group_by(ImageRow.project_id)
        )
        doubted = (
            select(ImageRow.project_id, func.count())
            .join(FindingRow, FindingRow.image_id == ImageRow.id)
            .where(~FindingRow.dismissed, ImageRow.project_id.in_(found.keys()))
            .group_by(ImageRow.project_id)
        )
        to_review = Counter(dict((await self._session.execute(unsure)).all()))
        to_review.update(dict((await self._session.execute(doubted)).all()))
        unsearched = dict(
            (
                await self._session.execute(
                    select(ImageRow.project_id, func.count())
                    .where(*UNSEARCHED, ImageRow.project_id.in_(found.keys()))
                    .group_by(ImageRow.project_id)
                )
            ).all()
        )
        return [
            p.model_copy(
                update={
                    "class_boxes": found[p.id],
                    "to_review": to_review[p.id],
                    "unsearched": unsearched.get(p.id, 0),
                    # Only a mode that leaves photos out ranks those in it.
                    **(
                        {"mode_images": p.images, "mode_done": p.done}
                        if p.mode.kind == ModeKind.ALL
                        else {}
                    ),
                }
            )
            for p in projects
        ]

    async def create(
        self,
        name: str,
        folder: str,
        classes: list[str],
        photos: dict[str, dict[str, list[str]]],
        saving: Saving | None = None,
        categories: dict[str, CategoryUse] | None = None,
    ) -> Project:
        """`photos` are paths, in order, each with its labels (`folders.by_label`)."""
        kept = (saving or Saving()).model_dump(mode="json")
        row = ProjectRow(
            name=name,
            folder=folder,
            classes=classes,
            saving=kept,
            categories=categories or {},
        )
        self._session.add(row)
        await self._session.flush()
        images = [
            {"project_id": row.id, "position": position, "path": path, "labels": labels}
            for position, (path, labels) in enumerate(photos.items())
        ]
        await self._session.execute(insert(ImageRow), images)
        return await self.get(row.id)

    async def delete(self, project_id: int) -> None:
        # Its images and boxes go with it (the foreign keys cascade).
        await self._session.execute(delete(ProjectRow).where(ProjectRow.id == project_id))

    async def set_classes(self, project_id: int, classes: list[str]) -> None:
        change = update(ProjectRow).where(ProjectRow.id == project_id).values(classes=classes)
        await self._session.execute(change)

    async def set_hints(self, project_id: int, hints: dict[str, ClassHint]) -> None:
        kept = {name: hint.model_dump(mode="json") for name, hint in hints.items()}
        change = update(ProjectRow).where(ProjectRow.id == project_id).values(class_hints=kept)
        await self._session.execute(change)

    async def set_categories(self, project_id: int, categories: dict[str, CategoryUse]) -> None:
        change = update(ProjectRow).where(ProjectRow.id == project_id)
        await self._session.execute(change.values(categories=categories))

    async def set_saving(self, project_id: int, saving: Saving) -> None:
        kept = saving.model_dump(mode="json")
        change = update(ProjectRow).where(ProjectRow.id == project_id).values(saving=kept)
        await self._session.execute(change)

    async def set_mode(self, project_id: int, mode: Mode) -> None:
        kept = mode.model_dump(mode="json", include=set(Mode.model_fields))
        change = update(ProjectRow).where(ProjectRow.id == project_id).values(mode=kept)
        await self._session.execute(change)

    async def classes_in_use(self, project_id: int) -> set[str]:
        used = (
            select(BoxRow.class_name)
            .join(ImageRow, ImageRow.id == BoxRow.image_id)
            .where(ImageRow.project_id == project_id)
            .distinct()
        )
        kept = select(ImageRow.class_counts).where(
            ImageRow.project_id == project_id, ImageRow.kept_in.is_not(None)
        )
        in_files = {name for counts in await self._session.scalars(kept) for name in counts}
        return set(await self._session.scalars(used)) | in_files

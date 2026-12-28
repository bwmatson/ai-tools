"""Projects, with their counts of photos."""

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.tables import BoxRow, ImageRow, ProjectRow
from src.models import REVIEW_BELOW, Project

COUNTED = (
    select(
        ProjectRow.id,
        ProjectRow.name,
        ProjectRow.folder,
        ProjectRow.classes,
        func.count(ImageRow.id).label("images"),
        func.count(ImageRow.id).filter(ImageRow.done).label("done"),
    )
    .outerjoin(ImageRow, ImageRow.project_id == ProjectRow.id)
    .group_by(ProjectRow.id)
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
        to_review = dict((await self._session.execute(unsure)).all())
        return [
            p.model_copy(update={"class_boxes": found[p.id], "to_review": to_review.get(p.id, 0)})
            for p in projects
        ]

    async def create(self, name: str, folder: str, classes: list[str], paths: list[str]) -> Project:
        row = ProjectRow(name=name, folder=folder, classes=classes)
        self._session.add(row)
        await self._session.flush()
        images = [
            {"project_id": row.id, "position": position, "path": path}
            for position, path in enumerate(paths)
        ]
        await self._session.execute(insert(ImageRow), images)
        return Project(
            id=row.id, name=name, folder=folder, classes=classes, images=len(paths), done=0
        )

    async def delete(self, project_id: int) -> None:
        # Its images and boxes go with it (the foreign keys cascade).
        await self._session.execute(delete(ProjectRow).where(ProjectRow.id == project_id))

    async def set_classes(self, project_id: int, classes: list[str]) -> None:
        change = update(ProjectRow).where(ProjectRow.id == project_id).values(classes=classes)
        await self._session.execute(change)

    async def classes_in_use(self, project_id: int) -> set[str]:
        used = (
            select(BoxRow.class_name)
            .join(ImageRow, ImageRow.id == BoxRow.image_id)
            .where(ImageRow.project_id == project_id)
            .distinct()
        )
        return set(await self._session.scalars(used))

"""A project's photos and the boxes on them."""

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.tables import BoxRow, FindingRow, ImageRow
from src.models import REVIEW_BELOW, Box, Finding, ImageRecord

BOX_FIELDS = tuple(Box.model_fields)


FINDING_FIELDS = ("kind", "class_name", "x", "y", "width", "height", "score")


def _record(row: ImageRow, boxes: list[Box], findings: list[Finding]) -> ImageRecord:
    return ImageRecord(
        id=row.id,
        position=row.position,
        path=row.path,
        width=row.width,
        height=row.height,
        done=row.done,
        boxes=boxes,
        suggested_by=row.suggested_by,
        findings=findings,
        priority=row.priority,
    )


class ImageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _boxes(self, *where) -> dict[int, list[Box]]:
        found: dict[int, list[Box]] = {}
        for row in await self._session.scalars(select(BoxRow).where(*where).order_by(BoxRow.id)):
            box = Box.model_validate({name: getattr(row, name) for name in BOX_FIELDS})
            found.setdefault(row.image_id, []).append(box)
        return found

    async def _findings(self, *where) -> dict[int, list[Finding]]:
        found: dict[int, list[Finding]] = {}
        rows = select(FindingRow).where(*where).order_by(FindingRow.score.desc())
        for row in await self._session.scalars(rows):
            finding = Finding.model_validate(row, from_attributes=True)
            found.setdefault(row.image_id, []).append(finding)
        return found

    async def set_findings(self, image_id: int, findings: list[Finding]) -> None:
        """Replace those not looked at yet. One like a dismissed one is left out."""
        dismissed = (
            await self._findings(FindingRow.image_id == image_id, FindingRow.dismissed)
        ).get(image_id, [])
        await self._session.execute(
            delete(FindingRow).where(FindingRow.image_id == image_id, ~FindingRow.dismissed)
        )
        rows = [
            {"image_id": image_id, **finding.model_dump(mode="json", include=set(FINDING_FIELDS))}
            for finding in findings
            if not any(
                d.class_name == finding.class_name and d.overlap(finding) >= 0.5 for d in dismissed
            )
        ]
        if rows:
            await self._session.execute(insert(FindingRow), rows)

    async def dismiss(self, image_id: int, finding_id: int) -> bool:
        change = update(FindingRow).where(
            FindingRow.id == finding_id, FindingRow.image_id == image_id
        )
        return bool((await self._session.execute(change.values(dismissed=True))).rowcount)

    async def settle(self, image_id: int, boxes: list[Box]) -> list[Finding]:
        """Drop the findings the photo's boxes now have; those still open."""
        open_ = (await self._findings(FindingRow.image_id == image_id, ~FindingRow.dismissed)).get(
            image_id, []
        )
        settled = {f.id for f in open_ if f.settled(boxes)}
        if settled:
            await self._session.execute(delete(FindingRow).where(FindingRow.id.in_(settled)))
        return [f for f in open_ if f.id not in settled]

    async def get(self, project_id: int, position: int) -> ImageRecord | None:
        row = await self._session.scalar(
            select(ImageRow).where(ImageRow.project_id == project_id, ImageRow.position == position)
        )
        if not row:
            return None
        boxes = await self._boxes(BoxRow.image_id == row.id)
        found = await self._findings(FindingRow.image_id == row.id, ~FindingRow.dismissed)
        return _record(row, boxes.get(row.id, []), found.get(row.id, []))

    async def of_project(self, project_id: int, done_only: bool = False) -> list[ImageRecord]:
        wanted = [ImageRow.project_id == project_id, *([ImageRow.done] if done_only else [])]
        rows = list(
            await self._session.scalars(select(ImageRow).where(*wanted).order_by(ImageRow.position))
        )
        boxes = await self._boxes(BoxRow.image_id.in_(select(ImageRow.id).where(*wanted)))
        # Findings are left out: the worker, which asks for all the photos, makes them.
        return [_record(row, boxes.get(row.id, []), []) for row in rows]

    async def boxed(self, folder: str) -> list[tuple[str, str]]:
        """(path, class) for every photo under `folder` with a box of that class that
        a person accepted, in any project."""
        query = (
            select(ImageRow.path, BoxRow.class_name)
            .join(BoxRow, BoxRow.image_id == ImageRow.id)
            .where(~BoxRow.suggested)
            .distinct()
            .order_by(ImageRow.path)
        )
        if folder:
            query = query.where(ImageRow.path.startswith(f"{folder}/", autoescape=True))
        return [(path, name) for path, name in await self._session.execute(query)]

    async def boxes_on(
        self, paths: list[str], classes: list[str]
    ) -> dict[str, list[tuple[float, float, float, float]]]:
        """The accepted boxes on these photos, in any project: x, y, width, height."""
        query = (
            select(ImageRow.path, BoxRow.x, BoxRow.y, BoxRow.width, BoxRow.height)
            .join(BoxRow, BoxRow.image_id == ImageRow.id)
            .where(~BoxRow.suggested, ImageRow.path.in_(paths))
            .order_by(BoxRow.id)
        )
        if classes:
            query = query.where(BoxRow.class_name.in_(classes))
        found: dict[str, list[tuple[float, float, float, float]]] = {}
        for path, *box in await self._session.execute(query):
            if tuple(box) not in found.setdefault(path, []):
                found[path].append(tuple(box))
        return found

    async def set_size(self, image_id: int, width: int, height: int) -> None:
        change = update(ImageRow).where(ImageRow.id == image_id)
        await self._session.execute(change.values(width=width, height=height))

    async def set_suggested_by(self, image_id: int, by: str) -> None:
        change = update(ImageRow).where(ImageRow.id == image_id)
        await self._session.execute(change.values(suggested_by=by))

    async def save(self, image_id: int, boxes: list[Box], done: bool) -> None:
        """Replace the photo's boxes."""
        await self._session.execute(
            update(ImageRow).where(ImageRow.id == image_id).values(done=done)
        )
        await self._session.execute(delete(BoxRow).where(BoxRow.image_id == image_id))
        if boxes:
            rows = [{"image_id": image_id, **box.model_dump()} for box in boxes]
            await self._session.execute(insert(BoxRow), rows)

    async def next_unsure(self, project_id: int, after: int) -> int | None:
        """The first photo after `after`, wrapping round, with a box to review."""
        unsure = select(BoxRow.image_id).where(
            BoxRow.score < REVIEW_BELOW, ~BoxRow.reviewed, ~BoxRow.suggested
        )
        doubted = select(FindingRow.image_id).where(~FindingRow.dismissed)
        return await self._session.scalar(
            select(ImageRow.position)
            .where(
                ImageRow.project_id == project_id,
                or_(ImageRow.id.in_(unsure), ImageRow.id.in_(doubted)),
            )
            .order_by(ImageRow.position <= after, ImageRow.position)
            .limit(1)
        )

    async def next_unlabelled(self, project_id: int, after: int) -> int | None:
        """The next photo not done after `after`, wrapping round; None if all are. By
        priority where photos have one, else by position."""
        reached = await self._session.scalar(
            select(ImageRow.priority).where(
                ImageRow.project_id == project_id, ImageRow.position == after
            )
        )
        ranked = [] if reached is None else [ImageRow.priority <= reached]
        return await self._session.scalar(
            select(ImageRow.position)
            .where(ImageRow.project_id == project_id, ~ImageRow.done)
            .order_by(
                ImageRow.priority.is_(None),
                *ranked,
                ImageRow.priority,
                ImageRow.position <= after,
                ImageRow.position,
            )
            .limit(1)
        )

    async def set_priorities(self, project_id: int, positions: list[int]) -> None:
        """Replace the project's order. Positions it doesn't have are ignored."""
        rows = await self._session.execute(
            select(ImageRow.position, ImageRow.id).where(ImageRow.project_id == project_id)
        )
        ids = dict(rows.tuples().all())
        await self._session.execute(
            update(ImageRow).where(ImageRow.project_id == project_id).values(priority=None)
        )
        changes = [
            {"id": ids[position], "priority": rank}
            for rank, position in enumerate(dict.fromkeys(positions))
            if position in ids
        ]
        if changes:
            await self._session.execute(update(ImageRow), changes)

"""A project's photos and the boxes on them."""

from sqlalchemy import delete, func, insert, null, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.clues import added_in, with_added
from src.db.tables import BoxRow, FindingRow, ImageRow
from src.models import REVIEW_BELOW, Around, Box, DatasetFormat, Finding, ImageRecord, ModeKind

BOX_FIELDS = tuple(Box.model_fields)


# Photos with something for a person to look at again.
UNSURE = or_(
    ImageRow.id.in_(
        select(BoxRow.image_id).where(
            BoxRow.score < REVIEW_BELOW, ~BoxRow.reviewed, ~BoxRow.suggested
        )
    ),
    ImageRow.id.in_(select(FindingRow.image_id).where(~FindingRow.dismissed)),
)
FINDING_FIELDS = ("kind", "class_name", "x", "y", "width", "height", "score")


def _record(row: ImageRow, boxes: list[Box], findings: list[Finding]) -> ImageRecord:
    return ImageRecord(
        id=row.id,
        position=row.position,
        path=row.path,
        width=row.width,
        height=row.height,
        done=row.done,
        draft=row.draft,
        confirmed=row.confirmed,
        revision=row.revision,
        written=row.written,
        write_error=row.write_error,
        kept_in=row.kept_in,
        absent=row.absent,
        boxes=boxes,
        suggested_by=row.suggested_by,
        findings=findings,
        priority=row.priority,
        labels=row.labels,
        mode_rank=row.mode_rank,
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
            kept = [ImageRow.path.startswith(f"{folder}/", autoescape=True)]
        else:
            kept = []
        found = [(path, name) for path, name in await self._session.execute(query)]
        return sorted({*found, *await self._classes_in_files(*kept)})

    async def _classes_in_files(self, *where) -> list[tuple[str, str]]:
        """(path, class) for photos whose boxes are only in files."""
        query = select(ImageRow.path, ImageRow.class_counts)
        rows = await self._session.execute(query.where(ImageRow.kept_in.is_not(None), *where))
        return [(path, name) for path, counts in rows for name in counts]

    async def in_files_on(self, paths: list[str]) -> list[tuple[int, ImageRecord]]:
        """These photos where their boxes are only in files, each with its project."""
        query = select(ImageRow).where(ImageRow.path.in_(paths), ImageRow.kept_in.is_not(None))
        return [
            (row.project_id, _record(row, [], [])) for row in await self._session.scalars(query)
        ]

    async def by_ids(self, ids: list[int]) -> list[tuple[int, ImageRecord]]:
        """These photos with their boxes, each with its project."""
        rows = list(await self._session.scalars(select(ImageRow).where(ImageRow.id.in_(ids))))
        boxes = await self._boxes(BoxRow.image_id.in_(ids))
        return [(row.project_id, _record(row, boxes.get(row.id, []), [])) for row in rows]

    async def keep_in_files(
        self, image: ImageRecord, format: DatasetFormat, counts: dict[str, int]
    ) -> None:
        """Drop the photo's boxes from the database, unless it was changed since
        `image` was read. Locks its row first, as `save` does."""
        change = update(ImageRow).where(
            ImageRow.id == image.id, ImageRow.done, ImageRow.revision == image.revision
        )
        values = {"kept_in": format.value, "class_counts": counts}
        if (await self._session.execute(change.values(values))).rowcount:
            await self._session.execute(delete(BoxRow).where(BoxRow.image_id == image.id))

    async def take_back(self, image: ImageRecord, boxes: list[Box]) -> bool:
        """Put boxes read from the photo's file in the database, unless it was
        changed since `image` was read."""
        change = update(ImageRow).where(
            ImageRow.id == image.id, ImageRow.done, ImageRow.revision == image.revision
        )
        if not (await self._session.execute(change.values(done=True))).rowcount:
            return False
        await self.save(image.id, boxes, True)
        return True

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
        """Replace the photo's boxes, and have them in the database."""
        values = {"done": done, "kept_in": None, "class_counts": null()}
        await self._session.execute(update(ImageRow).where(ImageRow.id == image_id).values(values))
        await self._session.execute(delete(BoxRow).where(BoxRow.image_id == image_id))
        if boxes:
            rows = [{"image_id": image_id, **box.model_dump()} for box in boxes]
            await self._session.execute(insert(BoxRow), rows)

    async def changed(self, image_id: int, draft: bool, confirmed: bool) -> None:
        """A person changed or confirmed the boxes, so the files are behind."""
        values = {"draft": draft, "confirmed": confirmed, "revision": ImageRow.revision + 1}
        await self._session.execute(update(ImageRow).where(ImageRow.id == image_id).values(values))

    async def rewrite(self, project_id: int) -> None:
        """Every photo a person has worked on is to be written to the files again."""
        worked_on = or_(ImageRow.done, ImageRow.draft)
        await self._session.execute(
            update(ImageRow)
            .where(ImageRow.project_id == project_id, worked_on)
            .values(revision=ImageRow.revision + 1, write_error=None)
        )

    async def behind(self, project_id: int, skip: set[int], limit: int) -> list[ImageRecord]:
        """Photos with a newer revision than is in the files, but for `skip`."""
        query = select(ImageRow).where(
            ImageRow.project_id == project_id,
            ImageRow.revision > ImageRow.written,
            ImageRow.width.is_not(None),
            ImageRow.id.not_in(skip),
        )
        rows = list(await self._session.scalars(query.order_by(ImageRow.position).limit(limit)))
        boxes = await self._boxes(BoxRow.image_id.in_([row.id for row in rows]), ~BoxRow.suggested)
        return [_record(row, boxes.get(row.id, []), []) for row in rows]

    async def report(self, image_id: int, revision: int, written: bool, error: str | None) -> None:
        """How writing that revision went. A later one may be waiting already."""
        values: dict = {"write_error": error}
        if written:
            values["written"] = revision
        await self._session.execute(
            update(ImageRow)
            .where(ImageRow.id == image_id, ImageRow.written < revision)
            .values(values)
        )

    async def paths(self, project_id: int) -> list[str]:
        query = select(ImageRow.path).where(ImageRow.project_id == project_id)
        return list(await self._session.scalars(query.order_by(ImageRow.position)))

    async def next_unsure(self, project_id: int, after: int) -> int | None:
        """The first photo after `after`, wrapping round, with a box to review."""
        return await self._session.scalar(
            select(ImageRow.position)
            .where(ImageRow.project_id == project_id, UNSURE)
            .order_by(ImageRow.position <= after, ImageRow.position)
            .limit(1)
        )

    async def unsure(self, project_id: int) -> list[int]:
        """Positions of the photos with something to review."""
        query = select(ImageRow.position).where(ImageRow.project_id == project_id, UNSURE)
        return list(await self._session.scalars(query.order_by(ImageRow.position)))

    async def next_unlabelled(self, project_id: int, after: int, mode: ModeKind) -> int | None:
        """The next photo of the mode not done after `after`, wrapping round; None if
        all are. A search's best match first; otherwise by priority where photos have
        one, else by position."""
        here = (
            await self._session.execute(
                select(ImageRow.priority, ImageRow.mode_rank).where(
                    ImageRow.project_id == project_id, ImageRow.position == after
                )
            )
        ).first()
        query = select(ImageRow.position).where(ImageRow.project_id == project_id, ~ImageRow.done)
        if mode != ModeKind.ALL:
            query = query.where(ImageRow.mode_rank.is_not(None))
        if mode == ModeKind.SIMILAR:
            reached = -1 if here is None or here.mode_rank is None else here.mode_rank
            order = [ImageRow.mode_rank <= reached, ImageRow.mode_rank]
        else:
            ranked = here is not None and here.priority is not None
            order = [
                ImageRow.priority.is_(None),
                *([ImageRow.priority <= here.priority] if ranked else []),
                ImageRow.priority,
                ImageRow.position <= after,
                ImageRow.position,
            ]
        return await self._session.scalar(query.order_by(*order).limit(1))

    async def around(self, project_id: int, position: int, mode: ModeKind) -> Around:
        """The photo's place in the mode, and those before and after it."""
        key = ImageRow.position if mode == ModeKind.ALL else ImageRow.mode_rank
        mine = ImageRow.project_id == project_id
        here = await self._session.scalar(select(key).where(mine, ImageRow.position == position))
        # One that isn't in the mode comes before all that are.
        at = -1 if here is None else here

        async def nearest(where, order) -> int | None:
            query = select(ImageRow.position).where(mine, where).order_by(order).limit(1)
            return await self._session.scalar(query)

        upto = await self._session.scalar(select(func.count()).where(mine, key <= at))
        return Around(
            place=None if here is None else upto,
            previous=await nearest(key < at, key.desc()),
            next=await nearest(key > at, key),
        )

    async def _rank(self, project_id: int, column: str, positions: list[int]) -> int:
        """Number the photos at these positions in `column`, and clear the others'.
        Positions the project doesn't have are ignored. How many were numbered."""
        rows = await self._session.execute(
            select(ImageRow.position, ImageRow.id).where(ImageRow.project_id == project_id)
        )
        ids = dict(rows.tuples().all())
        await self._session.execute(
            update(ImageRow).where(ImageRow.project_id == project_id).values({column: None})
        )
        changes = [
            {"id": ids[position], column: rank}
            for rank, position in enumerate(dict.fromkeys(positions))
            if position in ids
        ]
        if changes:
            await self._session.execute(update(ImageRow), changes)
        return len(changes)

    async def set_priorities(self, project_id: int, positions: list[int]) -> None:
        """Replace the project's order."""
        await self._rank(project_id, "priority", positions)

    async def set_mode(self, project_id: int, positions: list[int]) -> int:
        """Replace the photos in the project's mode, in this order."""
        return await self._rank(project_id, "mode_rank", positions)

    async def labelled(self, project_id: int) -> list[tuple[int, str, dict[str, list[str]]]]:
        """(position, path, labels) of every photo, in order."""
        query = select(ImageRow.position, ImageRow.path, ImageRow.labels)
        rows = await self._session.execute(
            query.where(ImageRow.project_id == project_id).order_by(ImageRow.position)
        )
        return [tuple(row) for row in rows]

    async def set_clues(
        self, image_id: int, labels: dict[str, list[str]], absent: list[str]
    ) -> None:
        change = update(ImageRow).where(ImageRow.id == image_id)
        await self._session.execute(change.values(labels=labels, absent=absent))

    async def absent(self, project_id: int) -> dict[str, list[str]]:
        """The classes said not to be there, by path, on the photos that have any."""
        query = select(ImageRow.path, ImageRow.absent)
        rows = await self._session.execute(query.where(ImageRow.project_id == project_id))
        return {path: absent for path, absent in rows if absent}

    async def boxed_in(self, project_id: int) -> list[tuple[str, str]]:
        """(path, class) for the project's photos with an accepted box of that class."""
        query = (
            select(ImageRow.path, BoxRow.class_name)
            .join(BoxRow, BoxRow.image_id == ImageRow.id)
            .where(~BoxRow.suggested, ImageRow.project_id == project_id)
            .distinct()
        )
        found = [(path, name) for path, name in await self._session.execute(query)]
        return found + await self._classes_in_files(ImageRow.project_id == project_id)

    async def refresh(self, project_id: int, photos: dict[str, dict[str, list[str]]]) -> int:
        """Give the photos these labels, and add those the project doesn't have, last.
        Labels a person added stay. How many photos were added."""
        rows = await self._session.execute(
            select(ImageRow.path, ImageRow.id, ImageRow.position, ImageRow.labels).where(
                ImageRow.project_id == project_id
            )
        )
        known = {path: (id_, position, labels) for path, id_, position, labels in rows}
        changes = [
            {"id": known[path][0], "labels": with_added(labels, added_in(known[path][2]))}
            for path, labels in photos.items()
            if path in known
        ]
        if changes:
            await self._session.execute(update(ImageRow), changes)
        start = max((position for _, position, _ in known.values()), default=-1) + 1
        new = [path for path in photos if path not in known]
        rows = [
            {"project_id": project_id, "position": position, "path": path, "labels": photos[path]}
            for position, path in enumerate(new, start)
        ]
        if rows:
            await self._session.execute(insert(ImageRow), rows)
        return len(rows)

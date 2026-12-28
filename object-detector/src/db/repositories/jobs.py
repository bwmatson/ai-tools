"""The worker's queue."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.tables import JobRow
from src.models import HISTORY_KEPT, Job, JobEvent, JobKind, JobStatus, JobUpdate


def _due():
    """Queued, and not waiting to try again later."""
    return (
        JobRow.status == JobStatus.QUEUED.value,
        or_(JobRow.not_before.is_(None), JobRow.not_before <= datetime.now(UTC)),
    )


def _with_event(history: list, message: str, progress: float | None) -> list:
    """A new list, so the change is seen; the newest entries are kept."""
    event = JobEvent(at=datetime.now(UTC), message=message, progress=progress)
    return [*history, event.model_dump(mode="json")][-HISTORY_KEPT:]


def _job(row: JobRow) -> Job:
    return Job.model_validate(row, from_attributes=True)


class JobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, kind: JobKind, params: dict) -> Job:
        row = JobRow(kind=kind.value, params=params)
        self._session.add(row)
        await self._session.flush()
        await self._session.refresh(row)  # the columns the database filled in
        return _job(row)

    async def get(self, job_id: int) -> Job | None:
        row = await self._session.get(JobRow, job_id)
        return _job(row) if row else None

    async def newest(self, limit: int = 50) -> list[Job]:
        """Newest first."""
        rows = await self._session.scalars(select(JobRow).order_by(JobRow.id.desc()).limit(limit))
        return [_job(row).model_copy(update={"history": []}) for row in rows]

    async def claim(self) -> Job | None:
        """Mark the oldest queued job running and return it."""
        row = await self._session.scalar(
            select(JobRow)
            .where(*_due())
            .order_by(JobRow.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not row:
            return None
        row.status = JobStatus.RUNNING.value
        row.progress = None
        row.message = "started"  # not what an earlier try was waiting for
        row.history = _with_event(row.history, "started", None)
        await self._session.flush()
        return _job(row)

    async def due(self) -> int:
        return await self._session.scalar(select(func.count(JobRow.id)).where(*_due()))

    async def cancel(self, job_id: int) -> bool:
        """Stop a job that has not finished. False when it already had."""
        row = await self._session.get(JobRow, job_id, with_for_update=True)
        if not row or row.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
            return False
        row.status = JobStatus.CANCELLED.value
        row.message = "stopped by you"
        row.not_before = None
        row.history = _with_event(row.history, row.message, row.progress)
        await self._session.flush()
        return True

    async def update(self, job_id: int, changes: JobUpdate) -> None:
        current = await self._session.get(JobRow, job_id, with_for_update=True)
        # Whatever a stopped job still has to say comes too late.
        if current and current.status == JobStatus.CANCELLED:
            return
        values = changes.model_dump(exclude_none=True, mode="json")
        if wait := values.pop("retry_after_seconds", None):
            values["not_before"] = datetime.now(UTC) + timedelta(seconds=wait)
        said = changes.message
        if changes.status == JobStatus.DONE:
            values["progress"] = 1.0
        if said or changes.progress is not None:
            row = await self._session.get(JobRow, job_id)
            last = row.history[-1]["message"] if row.history else ""
            values["history"] = _with_event(row.history, said or last, values.get("progress"))
        if values:
            await self._session.execute(update(JobRow).where(JobRow.id == job_id).values(values))

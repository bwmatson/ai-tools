"""The worker's queue."""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.tables import JobRow
from src.models import Job, JobKind, JobStatus, JobUpdate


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
        return [_job(row) for row in rows]

    async def claim(self) -> Job | None:
        """Mark the oldest queued job running and return it."""
        row = await self._session.scalar(
            select(JobRow)
            .where(JobRow.status == JobStatus.QUEUED.value)
            .order_by(JobRow.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not row:
            return None
        row.status = JobStatus.RUNNING.value
        await self._session.flush()
        return _job(row)

    async def update(self, job_id: int, changes: JobUpdate) -> None:
        values = changes.model_dump(exclude_none=True, mode="json")
        if values:
            await self._session.execute(update(JobRow).where(JobRow.id == job_id).values(values))

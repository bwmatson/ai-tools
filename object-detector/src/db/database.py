"""The engine, and one transaction's worth of repositories."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import URL, event
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from src.db.repositories import ImageRepository, JobRepository, ProjectRepository
from src.settings import Settings


def database_url(settings: Settings) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.postgres_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


def make_engine(url: URL | str) -> AsyncEngine:
    if str(url).startswith("sqlite"):
        engine = create_async_engine(url)
        # SQLite ignores foreign keys, so cascades too, unless told not to.
        event.listen(
            engine.sync_engine,
            "connect",
            lambda connection, _: connection.execute("pragma foreign_keys=on"),
        )
        return engine
    # The server is another machine: drop connections that died meanwhile.
    return create_async_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 10})


class Repositories:
    def __init__(self, session) -> None:
        self.projects = ProjectRepository(session)
        self.images = ImageRepository(session)
        self.jobs = JobRepository(session)


class Database:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Repositories]:
        """Committed on leaving the block, rolled back if it raises."""
        async with self._sessions() as session, session.begin():
            yield Repositories(session)

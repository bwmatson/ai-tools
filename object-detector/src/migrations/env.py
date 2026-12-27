"""Alembic's environment. upgrade_head() (startup) hands it a connection; the
`alembic` command line hands it none, so it connects from the settings."""

import asyncio

from alembic import context
from sqlalchemy import text
from sqlalchemy.engine import Connection

from src.db.database import database_url, make_engine
from src.db.tables import Base
from src.settings import Settings

# Any fixed number: two instances starting at once wait on one another here.
MIGRATION_LOCK_KEY = 77300001


def run_migrations(connection: Connection) -> None:
    if connection.dialect.name == "postgresql":
        connection.execute(text("select pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_from_cli() -> None:
    engine = make_engine(database_url(Settings()))
    async with engine.begin() as connection:
        await connection.run_sync(run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("offline (--sql) migrations aren't supported: run against the database")
elif (given := context.config.attributes.get("connection")) is not None:
    run_migrations(given)
else:
    asyncio.run(run_migrations_from_cli())

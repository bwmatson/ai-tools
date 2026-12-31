import asyncio
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text
from src.db.database import make_engine
from src.db.migrate import MIGRATIONS, upgrade_head
from src.db.tables import Base


def url(tmp_path: Path) -> str:
    return f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"


def test_the_migrations_build_exactly_the_mapped_tables(tmp_path: Path) -> None:
    async def differences() -> list:
        engine = make_engine(url(tmp_path))
        await upgrade_head(engine)

        def compare(connection):
            context = MigrationContext.configure(connection, opts={"compare_type": False})
            return compare_metadata(context, Base.metadata)

        async with engine.connect() as connection:
            found = await connection.run_sync(compare)
        await engine.dispose()
        return found

    assert asyncio.run(differences()) == []


def test_a_database_made_before_alembic_is_adopted_with_its_rows(tmp_path: Path) -> None:
    async def adopt() -> tuple:
        engine = make_engine(url(tmp_path))
        async with engine.begin() as db:
            await db.execute(
                text(
                    "create table projects (id integer primary key, name text, folder text, "
                    "classes json, created_at datetime)"
                )
            )
            await db.execute(
                text(
                    "create table images (id integer primary key, project_id integer, "
                    "position integer, path text, width integer, height integer, done boolean)"
                )
            )
            await db.execute(
                text(
                    "create table boxes (id integer primary key, image_id integer, "
                    "class_name text, x real, y real, width real, height real)"
                )
            )
            await db.execute(text("insert into boxes values (1, 1, 'cat', 1, 2, 3, 4)"))
        await upgrade_head(engine)
        async with engine.connect() as db:
            box = (await db.execute(text("select class_name, suggested from boxes"))).one()
            jobs = (await db.execute(text("select count(*) from jobs"))).scalar()
        await engine.dispose()
        return tuple(box), jobs

    assert asyncio.run(adopt()) == (("cat", 0), 0)


def test_every_migration_can_be_undone_and_done_again(tmp_path: Path) -> None:
    def there_and_back(connection) -> None:
        settings = Config()
        settings.set_main_option("script_location", str(MIGRATIONS))
        settings.attributes["connection"] = connection
        command.upgrade(settings, "head")
        command.downgrade(settings, "0002")
        command.upgrade(settings, "head")

    async def run() -> None:
        engine = make_engine(url(tmp_path))
        async with engine.begin() as connection:
            await connection.run_sync(there_and_back)
        await engine.dispose()

    asyncio.run(run())


def test_the_database_is_not_downgraded_past_boxes_only_files_have(tmp_path: Path) -> None:
    def there_and_back(connection) -> None:
        settings = Config()
        settings.set_main_option("script_location", str(MIGRATIONS))
        settings.attributes["connection"] = connection
        command.upgrade(settings, "head")
        connection.execute(
            text("insert into projects (name, folder, classes) values ('p','f','[]')")
        )
        connection.execute(
            text("insert into images (project_id, position, path, kept_in) values (1,0,'a','coco')")
        )
        with pytest.raises(RuntimeError, match="only in files"):
            command.downgrade(settings, "0010")

    async def run() -> None:
        engine = make_engine(url(tmp_path))
        async with engine.begin() as connection:
            await connection.run_sync(there_and_back)
        await engine.dispose()

    asyncio.run(run())

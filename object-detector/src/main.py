import asyncio
import logging

import uvicorn

from src.app import create_app
from src.db.database import Database, database_url, make_engine
from src.db.migrate import upgrade_head
from src.settings import Settings


def warn_about_exclusions(settings: Settings) -> None:
    """A mistyped excluded folder blocks nothing, so say which don't exist."""
    for name in settings.excluded_folders.split(","):
        name = name.strip().strip("/")
        if name and not (settings.images_root / name).is_dir():
            logging.warning("excluded folder not found, so nothing is blocked: %s", name)


async def serve(settings: Settings) -> None:
    warn_about_exclusions(settings)
    engine = make_engine(database_url(settings))
    await upgrade_head(engine)
    app = create_app(settings, Database(engine))
    # All interfaces inside the container; compose publishes it on loopback only.
    await uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=settings.port)).serve()
    await engine.dispose()


def main() -> None:
    asyncio.run(serve(Settings()))


if __name__ == "__main__":
    main()

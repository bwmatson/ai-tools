"""What one app keeps between requests, and how a handler gets it."""

import time
from typing import Annotated

from fastapi import Depends, Request

from src import folders
from src.annotation_reader import Reader
from src.db.database import Database
from src.settings import Settings
from src.tighten import Tightener


class AppState:
    def __init__(self, settings: Settings, database: Database) -> None:
        excluded = [name.strip().strip("/") for name in settings.excluded_folders.split(",")]
        self.root = folders.Root(path=settings.images_root, excluded=tuple(filter(None, excluded)))
        self.database = database
        self.tightener = Tightener(settings.sam_dir)
        self.reader = Reader(self.root)
        # The last folder's labels, and when they were read.
        self.scans: dict[str, tuple[float, folders.LabelScan]] = {}
        # Photos whose files couldn't be written, and when to try again.
        self.not_before: dict[int, float] = {}
        # When a worker last asked for work.
        self.worker_seen: float | None = None

    def waiting(self) -> set[int]:
        """The photos not to write yet."""
        now = time.monotonic()
        for image_id in [i for i, at in self.not_before.items() if at <= now]:
            del self.not_before[image_id]
        return set(self.not_before)


async def _state(request: Request) -> AppState:
    return request.app.state.detector


State = Annotated[AppState, Depends(_state)]

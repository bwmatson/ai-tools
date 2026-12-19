from collections.abc import Iterable, Iterator
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from ..config import DatasetEntry

DEFAULT_ENDPOINT = "https://huggingface.co"


class HubRow(BaseModel):
    """One row as the hub serves it: its id, and the dataset's own columns. The audio column
    is still encoded: `{"bytes": ..., "path": ...}`, as `datasets.Audio(decode=False)` gives it."""

    model_config = ConfigDict(frozen=True)

    row_id: str
    columns: dict[str, Any]


class Hub(Protocol):
    def check_access(self, entry: DatasetEntry, token: str | None) -> None:
        """Returns when `token` can read the entry at its revision; raises
        `huggingface_hub.errors`' GatedRepoError or RevisionNotFoundError when it cannot."""
        ...

    def rows(self, entry: DatasetEntry, token: str | None) -> Iterable[HubRow]:
        """The entry's rows at its pinned revision, in no promised order. A caller that keeps
        them all keeps every recording: look at each and let it go."""
        ...

    def row(self, entry: DatasetEntry, row_id: str, token: str | None) -> HubRow:
        """One of the rows `rows` served, by its id."""
        ...


class HuggingFaceHub:
    """The real hub, through `huggingface_hub` and `datasets`, at the pinned revision."""

    def __init__(self, endpoint: str = DEFAULT_ENDPOINT) -> None:
        self._endpoint = endpoint

    def check_access(self, entry: DatasetEntry, token: str | None) -> None:
        from huggingface_hub import HfApi

        api = HfApi(endpoint=self._endpoint, token=token)
        api.auth_check(entry.id, repo_type="dataset")
        api.dataset_info(entry.id, revision=entry.revision)

    def _dataset(self, entry: DatasetEntry, token: str | None):
        from datasets import Audio, load_dataset

        return load_dataset(
            entry.id, entry.config_name, split=entry.split, revision=entry.revision, token=token
        ).cast_column(entry.columns.audio, Audio(decode=False))

    def rows(self, entry: DatasetEntry, token: str | None) -> Iterator[HubRow]:
        for index, row in enumerate(self._dataset(entry, token)):
            yield HubRow(row_id=f"{index:08d}", columns=row)

    def row(self, entry: DatasetEntry, row_id: str, token: str | None) -> HubRow:
        return HubRow(row_id=row_id, columns=self._dataset(entry, token)[int(row_id)])

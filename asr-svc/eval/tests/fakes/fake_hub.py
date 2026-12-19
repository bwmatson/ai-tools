"""A stand-in for the Hugging Face hub: rows shaped the way `Audio(decode=False)` serves them
(the audio still encoded, as WAV bytes), and the errors `huggingface_hub` raises when a
dataset is gated, missing or unreachable.

It records what was asked, so a test can tell that no audio was requested. The audio is
a few synthetic tones, at a low sample rate so a 20 minute row stays small.
"""

import io
from collections.abc import Iterable

import httpx2
import numpy as np
import soundfile
from eval.config import DatasetEntry
from eval.datasets.hub import HubRow
from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError, RevisionNotFoundError

SAMPLE_RATE = 1000


def tone(duration_s: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    t = np.arange(round(duration_s * sample_rate)) / sample_rate
    return (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def wav_bytes(duration_s: float) -> bytes:
    buffer = io.BytesIO()
    soundfile.write(buffer, tone(duration_s), SAMPLE_RATE, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def _audio(duration_s: float) -> dict[str, object]:
    return {"bytes": wav_bytes(duration_s), "path": None}


def diarization_row(row_id: str, duration_s: float, speakers: int = 2) -> HubRow:
    """Contiguous turns over the whole recording, cycling through `speakers` labels."""
    turns = speakers * 2
    edges = [duration_s * i / turns for i in range(turns + 1)]
    return HubRow(
        row_id=row_id,
        columns={
            "audio": _audio(duration_s),
            "timestamps_start": edges[:-1],
            "timestamps_end": edges[1:],
            "speakers": [f"speaker_{i % speakers}" for i in range(turns)],
            "source": "synthetic",
        },
    )


def asr_row(row_id: str, duration_s: float, text: str) -> HubRow:
    return HubRow(
        row_id=row_id,
        columns={
            "id": row_id,
            "audio": _audio(duration_s),
            "text": text,
            "speaker_id": 1272,
            "chapter_id": 128104,
        },
    )


def _hub_error(
    error: type[GatedRepoError] | type[RevisionNotFoundError] | type[RepositoryNotFoundError],
    url: str,
) -> Exception:
    response = httpx2.Response(403, request=httpx2.Request("GET", url))
    return error("refused", response=response)


class FakeHub:
    """`gated`: dataset ids whose terms this token has not accepted. `missing`: (id, revision)
    pairs the hub does not have. `not_found`: ids the hub has no repository for.
    `unreachable`: ids whose request fails to connect."""

    def __init__(
        self,
        rows: dict[str, list[HubRow]],
        *,
        gated: Iterable[str] = (),
        missing: Iterable[tuple[str, str]] = (),
        not_found: Iterable[str] = (),
        unreachable: Iterable[str] = (),
    ) -> None:
        self._rows = rows
        self._gated = set(gated)
        self._missing = set(missing)
        self._not_found = set(not_found)
        self._unreachable = set(unreachable)
        self.access_checked: list[str] = []
        self.rows_requested: list[tuple[str, str]] = []
        self.rows_fetched: list[tuple[str, str]] = []

    def check_access(self, entry: DatasetEntry, token: str | None) -> None:
        self.access_checked.append(entry.id)
        url = f"https://huggingface.co/api/datasets/{entry.id}/revision/{entry.revision}"
        if entry.id in self._unreachable:
            raise httpx2.ConnectError("connection refused")
        if entry.id in self._not_found:
            raise _hub_error(RepositoryNotFoundError, url)
        if (entry.id, entry.revision) in self._missing:
            raise _hub_error(RevisionNotFoundError, url)
        if entry.id in self._gated:
            raise _hub_error(GatedRepoError, url)

    def rows(self, entry: DatasetEntry, token: str | None) -> Iterable[HubRow]:
        self.rows_requested.append((entry.id, entry.revision))
        return list(self._rows[entry.id])

    def row(self, entry: DatasetEntry, row_id: str, token: str | None) -> HubRow:
        self.rows_fetched.append((entry.id, row_id))
        return next(row for row in self._rows[entry.id] if row.row_id == row_id)

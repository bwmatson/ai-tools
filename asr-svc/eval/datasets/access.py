from collections.abc import Sequence
from typing import Literal

import httpx2  # the HTTP client `huggingface_hub` 2.x raises its connection errors from
from huggingface_hub.errors import (
    GatedRepoError,
    HfHubHTTPError,
    RepositoryNotFoundError,
    RevisionNotFoundError,
)
from pydantic import BaseModel, ConfigDict

from ..config import DatasetEntry
from .hub import Hub

# What a hub request raises when the hub is unreachable or refuses.
HUB_ERRORS = (HfHubHTTPError, httpx2.HTTPError)

Cause = Literal[
    "no token",
    "terms not accepted",
    "revision not found",
    "not found",
    "unreachable",
    "unverified",
]


class InaccessibleDataset(Exception):
    """A selected dataset cannot be read; the message is what the person reads."""


class NotRun(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset_id: str
    cause: Cause
    reason: str


class AccessCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    usable: tuple[DatasetEntry, ...]
    not_run: tuple[NotRun, ...]


def _not_run(entry: DatasetEntry, cause: Cause) -> NotRun:
    if cause == "unverified":
        reason = (
            f"dataset {entry.id} is skipped: its licence is not verified "
            "(verified = false); add --include-unverified to run it"
        )
    else:
        detail = {
            "no token": "it is gated and HF_TOKEN is not set",
            "terms not accepted": "the token's account has not accepted its terms",
            "revision not found": f"the hub has no revision {entry.revision}",
            "not found": "the hub has no such dataset, or it is private to another account",
            "unreachable": "the hub did not answer; check the network",
        }[cause]
        reason = (
            f"cannot read dataset {entry.id}: {cause} ({detail}). Accept its terms on "
            f"https://huggingface.co/datasets/{entry.id} and set HF_TOKEN to a token of that "
            "account."
        )
    return NotRun(dataset_id=entry.id, cause=cause, reason=reason)


def _problem(entry: DatasetEntry, hub: Hub, token: str | None) -> Cause | None:
    if entry.gated and token is None:
        return "no token"
    try:
        hub.check_access(entry, token)
    except GatedRepoError:
        return "terms not accepted"
    except RevisionNotFoundError:
        return "revision not found"
    except RepositoryNotFoundError:
        return "not found"
    except HUB_ERRORS:
        return "unreachable"
    return None


def check_access(
    entries: Sequence[DatasetEntry],
    hub: Hub,
    token: str | None,
    *,
    skip_inaccessible: bool = False,
    include_unverified: bool = False,
) -> AccessCheck:
    """Asks the hub about every entry before any audio is fetched. Raises InaccessibleDataset
    for the first one that cannot be read, unless `skip_inaccessible`, which lists it as not run."""
    usable: list[DatasetEntry] = []
    not_run: list[NotRun] = []
    for entry in entries:
        if not entry.verified and not include_unverified:
            not_run.append(_not_run(entry, "unverified"))
            continue
        cause = _problem(entry, hub, token)
        if cause is None:
            usable.append(entry)
            continue
        skipped = _not_run(entry, cause)
        if not skip_inaccessible:
            raise InaccessibleDataset(skipped.reason)
        not_run.append(skipped)
    return AccessCheck(usable=tuple(usable), not_run=tuple(not_run))

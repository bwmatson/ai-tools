import bisect
import io
import random
from typing import Any

import numpy as np
import soundfile
from pydantic import BaseModel, ConfigDict

from ..config import Config, DatasetEntry, Profile
from .clip import Clip, RefSegment
from .hub import Hub, HubRow


class _Candidate(BaseModel):
    """What choosing a row needs, with none of its audio."""

    model_config = ConfigDict(frozen=True)

    row_id: str
    duration_s: float
    segments: tuple[RefSegment, ...]


def _source(audio: dict[str, Any]) -> io.BytesIO | str:
    """The encoded audio of a row: its bytes, or the file the hub cached it in."""
    return io.BytesIO(audio["bytes"]) if audio.get("bytes") is not None else audio["path"]


def _segments(entry: DatasetEntry, row: HubRow) -> tuple[RefSegment, ...]:
    columns = entry.columns
    if not (columns.starts and columns.ends and columns.speakers):
        return ()
    return tuple(
        RefSegment(start=float(start), end=float(end), speaker=str(speaker))
        for start, end, speaker in zip(
            row.columns[columns.starts],
            row.columns[columns.ends],
            row.columns[columns.speakers],
            strict=True,
        )
    )


def _candidate(entry: DatasetEntry, row: HubRow) -> _Candidate:
    info = soundfile.info(_source(row.columns[entry.columns.audio]))
    return _Candidate(row_id=row.row_id, duration_s=info.duration, segments=_segments(entry, row))


def _clip(entry: DatasetEntry, row: HubRow, max_audio_s: float) -> Clip:
    """Decodes the row, only as far as `max_audio_s`; segments are clipped to that window. A
    transcript cannot be cut to a window, so only a row that fits keeps one."""
    audio = row.columns[entry.columns.audio]
    info = soundfile.info(_source(audio))
    samples, rate = soundfile.read(
        _source(audio), frames=round(max_audio_s * info.samplerate), dtype="float32"
    )
    if samples.ndim > 1:
        samples = samples.mean(axis=1, dtype=np.float32)
    duration_s = len(samples) / rate
    cropped = info.duration > max_audio_s
    segments = tuple(
        RefSegment(start=s.start, end=min(s.end, duration_s), speaker=s.speaker)
        for s in _segments(entry, row)
        if s.start < duration_s
    )
    text = row.columns[entry.columns.text] if entry.columns.text and not cropped else None
    return Clip(
        dataset_id=entry.id,
        row_id=row.row_id,
        audio=samples,
        sample_rate=rate,
        duration_s=duration_s,
        text=text,
        segments=segments,
        cropped=cropped,
    )


def _within(entry: DatasetEntry, profile: Profile, candidate: _Candidate) -> bool:
    """Do the profile's limits let this row be chosen?"""
    if profile.max_duration_s is not None and candidate.duration_s > profile.max_duration_s:
        return False
    if entry.role == "asr" and candidate.duration_s > profile.max_audio_s:
        return False
    speakers = len({s.speaker for s in candidate.segments})
    return profile.max_speakers is None or speakers <= profile.max_speakers


def _round_robin(buckets: list[list[_Candidate]], count: int) -> list[_Candidate]:
    """Up to `count` candidates, one from each bucket in turn. Empties the buckets."""
    chosen: list[_Candidate] = []
    while len(chosen) < count and any(buckets):
        for bucket in buckets:
            if bucket and len(chosen) < count:
                chosen.append(bucket.pop())
    return chosen


def select_clips(
    config: Config, entry: DatasetEntry, profile: Profile, hub: Hub, token: str | None = None
) -> list[Clip]:
    """The profile's clips of one dataset: filtered, round-robin over the duration buckets
    from rows sorted by id with the config's seed. Rows are looked at one by one and only the
    chosen ones are decoded, cropped to `max_audio_s`. An `asr` row longer than that is left
    out: cropping would leave it without its transcript."""
    buckets: list[list[_Candidate]] = [[] for _ in range(len(config.duration_buckets_s) + 1)]
    for row in hub.rows(entry, token):
        candidate = _candidate(entry, row)
        if _within(entry, profile, candidate):
            index = bisect.bisect(config.duration_buckets_s, candidate.duration_s)
            buckets[index].append(candidate)

    rng = random.Random(config.seed)
    for bucket in buckets:
        bucket.sort(key=lambda c: c.row_id)
        rng.shuffle(bucket)
    return [
        _clip(entry, hub.row(entry, candidate.row_id, token), profile.max_audio_s)
        for candidate in _round_robin(buckets, profile.clips_per_set)
    ]

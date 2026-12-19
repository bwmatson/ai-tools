import asyncio
import functools

import pytest
from fakes.fake_clock import FakeClock
from src.backends.residency import GpuResidency


class _Backend:
    def __init__(self, fail_on: str | None = None) -> None:
        self.moves: list[str] = []
        self._fail_on = fail_on

    async def move(self, device: str) -> None:
        if device == self._fail_on:
            raise RuntimeError("out of memory")
        self.moves.append(device)


def _sync(test):
    """Run an async test body to completion; the suite has no async plugin."""

    @functools.wraps(test)
    def run(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))

    return run


def _residency(clock: FakeClock, *backends: _Backend, idle_s: float = 600, device: str = "cuda"):
    return GpuResidency(clock, list(backends), device=device, idle_s=idle_s)


@_sync
async def test_first_lease_moves_to_gpu_and_cooldown_moves_back(clock: FakeClock) -> None:
    a, b = _Backend(), _Backend()
    residency = _residency(clock, a, b)

    await residency.acquire()
    assert a.moves == b.moves == ["cuda"]
    residency.release()
    await clock.until_sleeping()

    await clock.advance(599)
    assert residency.resident
    await clock.advance(1)
    assert not residency.resident
    assert a.moves == b.moves == ["cuda", "cpu"]


@_sync
async def test_a_new_lease_cancels_the_pending_unload(clock: FakeClock) -> None:
    a = _Backend()
    residency = _residency(clock, a)
    await residency.acquire()
    residency.release()
    await clock.until_sleeping()

    await clock.advance(300)
    await residency.acquire()  # already resident: no second move
    await clock.advance(1000)
    assert a.moves == ["cuda"]
    assert residency.resident

    residency.release()
    await clock.until_sleeping()
    await clock.advance(600)
    assert a.moves == ["cuda", "cpu"]


@_sync
async def test_never_unloads_while_any_lease_is_held(clock: FakeClock) -> None:
    a = _Backend()
    residency = _residency(clock, a)
    await residency.acquire()
    await residency.acquire()
    residency.release()
    await asyncio.sleep(0)
    await clock.advance(10_000)
    assert a.moves == ["cuda"]

    residency.release()
    await clock.until_sleeping()
    await clock.advance(600)
    assert a.moves == ["cuda", "cpu"]


@_sync
async def test_zero_idle_seconds_never_moves(clock: FakeClock) -> None:
    a = _Backend()
    residency = _residency(clock, a, idle_s=0)
    async with residency.lease():
        pass
    assert a.moves == []


@_sync
async def test_no_gpu_never_moves(clock: FakeClock) -> None:
    a = _Backend()
    residency = _residency(clock, a, device="cpu")
    async with residency.lease():
        pass
    assert a.moves == []


@_sync
async def test_a_failed_move_falls_back_to_the_cpu_and_retries_next_time(
    clock: FakeClock,
) -> None:
    a, b = _Backend(), _Backend(fail_on="cuda")
    residency = _residency(clock, a, b)

    async with residency.lease():
        assert not residency.resident
    assert a.moves == ["cuda", "cpu"]  # rolled back, nothing left half on the GPU

    b._fail_on = None
    await residency.acquire()
    assert residency.resident


@_sync
async def test_lease_releases_on_error(clock: FakeClock) -> None:
    a = _Backend()
    residency = _residency(clock, a)
    with pytest.raises(ValueError):
        async with residency.lease():
            raise ValueError
    await clock.until_sleeping()
    await clock.advance(600)
    assert a.moves == ["cuda", "cpu"]

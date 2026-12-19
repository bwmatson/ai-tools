"""The fake clock the timer tests share (asr-streaming-service task 2.5)."""

import asyncio

import pytest
from fakes.fake_clock import FakeClock


@pytest.mark.asyncio
async def test_a_sleeper_resolves_only_when_the_clock_passes_its_deadline():
    clock = FakeClock()
    sleeper = asyncio.create_task(clock.sleep(60))
    await asyncio.sleep(0)

    await clock.advance(59.9)
    assert not sleeper.done()

    await clock.advance(0.1)
    assert sleeper.done()
    assert clock.now() == pytest.approx(60.0)


@pytest.mark.asyncio
async def test_sleepers_wake_in_deadline_order_with_the_clock_at_their_deadline():
    clock = FakeClock()
    woke: list[tuple[str, float]] = []

    async def sleeper(name: str, seconds: float) -> None:
        await clock.sleep(seconds)
        woke.append((name, clock.now()))

    tasks = [asyncio.create_task(sleeper("late", 30)), asyncio.create_task(sleeper("early", 10))]
    await asyncio.sleep(0)

    await clock.advance(100)

    assert woke == [("early", 10.0), ("late", 30.0)]
    assert clock.now() == 100.0
    await asyncio.gather(*tasks)

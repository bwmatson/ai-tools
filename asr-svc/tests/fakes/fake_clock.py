"""A clock a test moves by hand (asr-streaming-service task 2.5), so a 60-second
timeout is tested without waiting. Code under test takes `now` and `sleep` as
injected callables; the test calls `advance`."""

import asyncio
import heapq
import itertools


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._now = start
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []
        self._order = itertools.count()  # ties wake in the order they went to sleep

    def now(self) -> float:
        """Monotonic seconds."""
        return self._now

    async def sleep(self, seconds: float) -> None:
        """Resolves only once the clock has been advanced to the deadline."""
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        heapq.heappush(self._sleepers, (self._now + seconds, next(self._order), future))
        await future

    async def until_sleeping(self, count: int = 1) -> None:
        """Yield to the loop until `count` live sleepers (not cancelled) are
        waiting, so a test
        advances time only once the code under test is waiting on it."""
        for _ in range(10_000):
            if sum(not f.done() for *_, f in self._sleepers) >= count:
                return
            await asyncio.sleep(0)
        raise AssertionError(f"fewer than {count} sleepers after 10000 loop turns")

    async def advance(self, seconds: float) -> None:
        """Move time forward, waking each due sleeper in deadline order and
        letting it run before the next one wakes."""
        target = self._now + seconds
        while self._sleepers and self._sleepers[0][0] <= target:
            deadline, _, future = heapq.heappop(self._sleepers)
            self._now = max(self._now, deadline)
            if not future.done():
                future.set_result(None)
                await asyncio.sleep(0)
        self._now = target

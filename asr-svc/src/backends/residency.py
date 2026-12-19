"""Keeps the models on the GPU only while something uses them.

Both models load into host memory. A session or file job holds a lease for its
whole run: the first lease moves the models to the GPU, and when the last one
ends the models go back to host memory after `idle_s` seconds, unless a new
lease arrives first. With `idle_s` 0, or no GPU, nothing moves."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol

from ..session.clock import Clock

logger = logging.getLogger(__name__)


class Movable(Protocol):
    async def move(self, device: str) -> None: ...


class GpuResidency:
    def __init__(
        self, clock: Clock, backends: list[Movable], *, device: str, idle_s: float
    ) -> None:
        self._clock = clock
        self._backends = backends
        self._device = device
        self._idle_s = idle_s
        self._leases = 0
        self._resident = False
        self._move_lock = asyncio.Lock()
        self._unload: asyncio.Task[None] | None = None
        self._unload_moving = False

    @property
    def enabled(self) -> bool:
        return self._idle_s > 0 and self._device != "cpu"

    @property
    def resident(self) -> bool:
        return self._resident

    @asynccontextmanager
    async def lease(self) -> AsyncIterator[None]:
        await self.acquire()
        try:
            yield
        finally:
            self.release()

    async def acquire(self) -> None:
        if not self.enabled:
            return
        self._leases += 1
        if self._unload is not None and not self._unload_moving:
            self._unload.cancel()
            self._unload = None
        try:
            async with self._move_lock:
                if not self._resident:
                    self._resident = await self._to_gpu()
        except BaseException:
            self.release()
            raise

    def release(self) -> None:
        if not self.enabled:
            return
        self._leases -= 1
        if self._leases == 0 and self._resident and self._unload is None:
            self._unload = asyncio.create_task(self._unload_later())

    async def aclose(self) -> None:
        if self._unload is not None and not self._unload_moving:
            self._unload.cancel()
        self._unload = None

    async def _to_gpu(self) -> bool:
        """True once every model is on the GPU. If it does not fit (or a move
        fails), everything goes back to host memory and the work runs there."""
        try:
            await self._move_all(self._device)
        except Exception:
            logger.exception("moving the models to %s failed; running on the CPU", self._device)
            try:
                await self._move_all("cpu")
            except Exception:
                logger.exception("moving the models back to the CPU failed")
            return False
        return True

    async def _move_all(self, device: str) -> None:
        for backend in self._backends:
            await backend.move(device)

    async def _unload_later(self) -> None:
        await self._clock.sleep(self._idle_s)
        async with self._move_lock:
            if self._leases > 0 or not self._resident:
                self._unload = None
                return
            self._unload_moving = True
            try:
                await self._move_all("cpu")
                self._resident = False
            except Exception:
                logger.exception("moving the models off the GPU failed; they stay resident")
            finally:
                self._unload_moving = False
                self._unload = None

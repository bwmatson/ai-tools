"""The GPU's memory, asked of shared-infra's gpu-broker as a lease.

The broker decides who gets the card: it stops the local LLM when that is idle
and in the way, and starts it again afterwards. Nothing here touches Docker.
"""

import fcntl
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
from pydantic import BaseModel

LLM = "llm-local"
TENANT = "object-detector"
POLL_SECONDS = 5
HEARTBEAT_SECONDS = 30
# Long enough for the broker to stop the LLM; past it the job is queued again.
WAIT_SECONDS = 60
# Between the rounds of a run already under way, where giving up loses its work.
ROUND_WAIT_SECONDS = 900
LLM_WAIT_SECONDS = 2700


class GpuBusyError(RuntimeError):
    """No memory to be had for now. The job is tried again later."""


class Lease(BaseModel):
    id: int
    state: str
    waiting_for: str = ""


class Gpu:
    def __init__(
        self,
        url: str,
        key: str,
        state_dir: Path,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        say: Callable[[str], None] = print,
    ) -> None:
        self._http = client or httpx.Client(base_url=url, headers={"X-Api-Key": key}, timeout=120)
        self._lock_file = state_dir / "gpu.lock"
        self._sleep, self._clock, self._say = sleep, clock, say
        self._held: Lease | None = None
        self._mib = 0
        self._stop = threading.Event()
        self._beating: threading.Thread | None = None

    def _send(self, method: str, path: str, **more) -> dict:
        try:
            response = self._http.request(method, path, **more)
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            # A wrong key or an impossible request won't get better by waiting.
            if status in (401, 403, 422):
                raise RuntimeError(
                    f"the GPU broker refused: {status} {error.response.text}"
                ) from error
            raise GpuBusyError(f"the GPU broker answered {status}") from error
        except httpx.HTTPError as error:
            raise GpuBusyError(f"the GPU broker can't be reached: {error}") from error
        return response.json()

    def acquire(self, mib: int, purpose: str = "", quiet_seconds: int | None = None) -> None:
        """Hold `mib` of GPU memory, keeping a lease already big enough.

        `quiet_seconds` marks a later round of a run: a shorter idle time of the
        LLM is enough, and it is worth waiting much longer."""
        if self._held and mib <= self._mib:
            return
        self.release()
        wanted = {
            "tenant": TENANT,
            "memory_mib": mib,
            "purpose": purpose,
            "quiet_seconds": quiet_seconds,
        }
        lease = Lease.model_validate(self._send("POST", "/v1/leases", json=wanted))
        wait = WAIT_SECONDS if quiet_seconds is None else ROUND_WAIT_SECONDS
        until = self._clock() + wait
        if lease.state == "queued":
            self._say(f"waiting for the GPU: {lease.waiting_for}")
        try:
            while lease.state == "queued" and self._clock() < until:
                self._sleep(POLL_SECONDS)
                lease = Lease.model_validate(self._send("GET", f"/v1/leases/{lease.id}"))
        except KeyboardInterrupt:
            # Left in the queue, it would be granted to nobody.
            self._send("DELETE", f"/v1/leases/{lease.id}")
            raise
        if lease.state != "granted":
            self._send("DELETE", f"/v1/leases/{lease.id}")
            raise GpuBusyError(lease.waiting_for or f"the lease is {lease.state}")
        self._held, self._mib = lease, mib
        self._stop = threading.Event()
        self._beating = threading.Thread(
            target=self._heartbeat, args=(lease.id, self._stop), daemon=True
        )
        self._beating.start()

    def _heartbeat(self, lease_id: int, stop: threading.Event) -> None:
        while not stop.wait(HEARTBEAT_SECONDS):
            try:
                # By the first beat the model is on the card.
                self._send("POST", f"/v1/leases/{lease_id}/heartbeat", json={"loaded": True})
            except RuntimeError as error:  # must not end the run
                self._say(f"GPU lease {lease_id}: {error}")

    def release(self) -> None:
        if not self._held:
            return
        lease, self._held = self._held, None
        self._stop.set()
        if self._beating:
            self._beating.join()
        try:
            self._send("DELETE", f"/v1/leases/{lease.id}")
        except RuntimeError as error:  # it expires by itself
            self._say(f"could not release GPU lease {lease.id}: {error}")

    def wait_for_llm(self) -> None:
        """Give up the GPU and wait until the local LLM answers again."""
        self.release()
        until = self._clock() + LLM_WAIT_SECONDS
        while LLM in self._send("GET", "/v1/status")["away"]:
            if self._clock() >= until:
                raise GpuBusyError("the local LLM did not come back")
            self._sleep(POLL_SECONDS)

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """One run at a time on this machine; its lease is given back at the end."""
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self._lock_file, "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise GpuBusyError("another object-detector run holds the GPU") from error
            try:
                yield
            finally:
                self.release()

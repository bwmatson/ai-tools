"""Frees the GPU for a run by stopping the local LLM, only when nobody is using it.

The server is shared-infra's llama.cpp container. Its watchdog restarts exited
containers within 30 seconds unless their restart policy is `no`, so the policy
is changed before stopping and put back afterwards.
"""

import fcntl
import json
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel, ConfigDict

POLL_SECONDS = 10
HEALTHY_TIMEOUT = 900
# The key stays inside the container: its own shell reads it.
SLOTS = 'curl -fsS -m 10 -H "Authorization: Bearer $LLM_API_KEY" http://localhost:8000/slots'


class LocalLLMInUseError(RuntimeError):
    """The local LLM is answering, or can't be asked. Nothing was stopped."""


class GpuBusyError(RuntimeError):
    """Still not enough GPU memory with the local LLM stopped."""


class Stopped(BaseModel):
    """What to put back."""

    model_config = ConfigDict(frozen=True)

    container: str
    restart_policy: str


Run = Callable[[list[str]], str]


def run_command(command: list[str]) -> str:
    done = subprocess.run(command, capture_output=True, text=True, timeout=300, check=True)
    return done.stdout


class Guard:
    def __init__(
        self,
        container: str,
        state_dir: Path,
        quiet_seconds: int = 300,
        run: Run = run_command,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        say: Callable[[str], None] = print,
    ) -> None:
        self.container = container
        self.state = state_dir / "gpu-guard.json"
        self.quiet_seconds = quiet_seconds
        self._run, self._sleep, self._clock, self._say = run, sleep, clock, say

    def free_mib(self) -> int:
        out = self._run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"])
        return int(out.split()[0])

    def holders(self) -> str:
        out = self._run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"]
        )
        return "; ".join(out.strip().splitlines()) or "no compute process listed"

    def _inspect(self, template: str) -> str:
        return self._run(["docker", "inspect", "-f", template, self.container]).strip()

    def running(self) -> bool:
        try:
            return self._inspect("{{.State.Running}}") == "true"
        except subprocess.CalledProcessError:
            return False  # no such container: nothing to stop

    def busy(self) -> bool:
        """Is it answering a request? Anything but a clear "no" counts as yes."""
        try:
            out = self._run(["docker", "exec", self.container, "sh", "-c", SLOTS])
            slots = json.loads(out)
            return not slots or any(slot["is_processing"] is not False for slot in slots)
        except (subprocess.SubprocessError, ValueError, KeyError, TypeError):
            return True

    def _wait_until_quiet(self, seconds: int) -> None:
        self._say(f"waiting for {seconds}s without a request to {self.container}")
        until = self._clock() + seconds
        while True:
            if self.busy():
                raise LocalLLMInUseError(
                    f"{self.container} is in use (or could not be asked); not starting"
                )
            left = until - self._clock()
            if left <= 0:
                return
            self._sleep(min(POLL_SECONDS, left))

    def acquire(self, required_mib: int, quiet_seconds: int | None = None) -> None:
        """Make `required_mib` of GPU memory free, stopping the LLM only if needed."""
        if self.free_mib() >= required_mib:
            return
        if self.running():
            self._wait_until_quiet(self.quiet_seconds if quiet_seconds is None else quiet_seconds)
            policy = self._inspect("{{.HostConfig.RestartPolicy.Name}}") or "no"
            if self.busy():  # once more, right before stopping
                raise LocalLLMInUseError(f"{self.container} just got a request; not starting")
            self.state.parent.mkdir(parents=True, exist_ok=True)
            stopped = Stopped(container=self.container, restart_policy=policy)
            self.state.write_text(stopped.model_dump_json())
            self._say(f"stopping {self.container}")
            self._run(["docker", "update", "--restart=no", self.container])
            self._run(["docker", "stop", self.container])
            self._sleep(5)  # the driver releases memory shortly after the process ends
        if (free := self.free_mib()) < required_mib:
            holders = self.holders()
            self.release()
            raise GpuBusyError(f"{free} MiB free, {required_mib} needed. Using the GPU: {holders}")

    def release(self) -> None:
        """Start the LLM again if this guard stopped it, and wait until it answers."""
        if not self.state.exists():
            return
        stopped = Stopped.model_validate_json(self.state.read_text())
        self._say(f"starting {stopped.container}")
        self._run(["docker", "update", f"--restart={stopped.restart_policy}", stopped.container])
        self._run(["docker", "start", stopped.container])
        until = self._clock() + HEALTHY_TIMEOUT
        template = "{{if .State.Health}}{{.State.Health.Status}}{{else}}healthy{{end}}"
        while self._run(["docker", "inspect", "-f", template, stopped.container]).strip() != (
            "healthy"
        ):
            if self._clock() >= until:
                raise RuntimeError(f"{stopped.container} did not become healthy again")
            self._sleep(POLL_SECONDS)
        self.state.unlink(missing_ok=True)  # the worker may have released it too

    def try_release(self) -> None:
        """release(), where failing must not end the worker or a finished run: with
        Docker down, say so and keep the record, to try again later."""
        try:
            self.release()
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            self._say(f"could not start {self.container} again, will retry: {error}")

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """One run at a time on this machine; the LLM is started again at the end."""
        self.state.parent.mkdir(parents=True, exist_ok=True)
        with open(self.state.with_suffix(".lock"), "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise GpuBusyError("another object-detector run holds the GPU") from error
            try:
                yield
            finally:
                self.try_release()

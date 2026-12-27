import json
import subprocess
from pathlib import Path

import pytest
from src.ml.guard import GpuBusyError, Guard, LocalLLMInUseError


class Machine:
    """docker and nvidia-smi, with a clock that only moves when the guard sleeps."""

    def __init__(self, free: int = 3000, freed: int = 20000) -> None:
        self.free_running, self.free_stopped = free, freed
        self.running, self.policy, self.now = True, "unless-stopped", 0.0
        self.slots: list | str = [{"is_processing": False}]
        self.busy_at: float | None = None
        self.commands: list[str] = []

    def run(self, command: list[str]) -> str:
        text = " ".join(command)
        self.commands.append(text)
        if "memory.free" in text:
            return f"{self.free_running if self.running else self.free_stopped}\n"
        if "compute-apps" in text:
            return "123, 9000 MiB\n"
        if command[1] == "exec":
            if self.busy_at is not None and self.now >= self.busy_at:
                return json.dumps([{"is_processing": True}])
            if isinstance(self.slots, str):
                raise subprocess.CalledProcessError(22, command)
            return json.dumps(self.slots)
        if "State.Running" in text:
            return f"{str(self.running).lower()}\n"
        if "RestartPolicy" in text:
            return f"{self.policy}\n"
        if "Health" in text:
            return "healthy\n"
        if command[1] == "update":
            self.policy = command[2].split("=")[1]
        if command[1] in ("stop", "start"):
            self.running = command[1] == "start"
        return ""

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def guard(machine: Machine, path: Path) -> Guard:
    return Guard(
        "llm",
        path,
        quiet_seconds=300,
        run=machine.run,
        sleep=machine.sleep,
        clock=lambda: machine.now,
        say=lambda _: None,
    )


def test_an_idle_server_is_stopped_so_it_stays_stopped_then_put_back(tmp_path: Path) -> None:
    machine = Machine()
    with guard(machine, tmp_path).exclusive():
        held = guard(machine, tmp_path)
        held.acquire(10000)
        assert (machine.running, machine.policy) == (False, "no")
        assert machine.now >= 300
    assert (machine.running, machine.policy) == (True, "unless-stopped")


def test_it_is_put_back_when_the_run_fails(tmp_path: Path) -> None:
    machine = Machine()
    with pytest.raises(RuntimeError, match="boom"), guard(machine, tmp_path).exclusive():
        guard(machine, tmp_path).acquire(10000)
        raise RuntimeError("boom")
    assert (machine.running, machine.policy) == (True, "unless-stopped")


@pytest.mark.parametrize("state", ["processing", "unreachable", "no slots", "later"])
def test_a_server_in_use_or_unknown_is_never_stopped(tmp_path: Path, state: str) -> None:
    machine = Machine()
    machine.slots = {
        "processing": [{"is_processing": True}],
        "unreachable": "",
        "no slots": [],
    }.get(state, machine.slots)
    if state == "later":
        machine.busy_at = 200
    with pytest.raises(LocalLLMInUseError):
        guard(machine, tmp_path).acquire(10000)
    assert machine.running and not any("stop" in c.split() for c in machine.commands)


def test_nothing_is_stopped_when_there_is_room_already(tmp_path: Path) -> None:
    machine = Machine(free=15000)
    guard(machine, tmp_path).acquire(10000)
    assert machine.running and machine.commands == [machine.commands[0]]


def test_too_little_memory_even_then_restores_and_names_the_holder(tmp_path: Path) -> None:
    machine = Machine(freed=5000)
    with pytest.raises(GpuBusyError, match="123, 9000 MiB"):
        guard(machine, tmp_path).acquire(10000)
    assert (machine.running, machine.policy) == (True, "unless-stopped")


def test_release_restores_after_a_killed_run(tmp_path: Path) -> None:
    machine = Machine()
    guard(machine, tmp_path).acquire(10000)  # and the process dies here
    guard(machine, tmp_path).release()
    assert (machine.running, machine.policy) == (True, "unless-stopped")


def test_a_run_succeeds_and_keeps_the_record_when_the_server_cannot_be_started(
    tmp_path: Path,
) -> None:
    said: list[str] = []
    state = tmp_path / "gpu-guard.json"
    state.write_text('{"container": "llm", "restart_policy": "always"}')

    def no_docker(command: list[str]) -> str:
        raise FileNotFoundError("docker")

    broken = Guard("llm", tmp_path, run=no_docker, say=said.append)
    with broken.exclusive():
        pass
    assert state.exists()
    assert "will retry" in said[-1]
    with pytest.raises(FileNotFoundError):
        broken.release()

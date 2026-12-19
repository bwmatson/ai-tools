"""`scripts/boot-mounts.sh` recreates what Docker Desktop started too early.

After a WSL restart, containers started before this distro's files are visible
to Docker get empty stand-ins for their bind mounts, for as long as they live.
The functions wait until a bind mount shows the checkout, then pick out the
containers with a bind mount from the home directory that started before that
moment. Run against a fake `docker` on PATH.
"""

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FUNCTIONS = REPO_ROOT / "scripts" / "boot-mounts.sh"
FAKE_DOCKER = REPO_ROOT / "tests" / "fixtures" / "fake_docker.py"

EARLY = "2026-09-30T13:20:08Z"
READY = "2026-09-30T13:20:34Z"
LATER = "2026-09-30T13:25:00Z"


def epoch(stamp: str) -> int:
    out = subprocess.run(["date", "-d", stamp, "+%s"], capture_output=True, text=True, check=True)
    return int(out.stdout)


def bash(tmp_path: Path, state: dict, script: str, **env: str) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    if not (bin_dir / "docker").exists():
        (bin_dir / "docker").symlink_to(FAKE_DOCKER)
    (tmp_path / "state.json").write_text(json.dumps(state))
    (tmp_path / "docker.log").touch()
    return subprocess.run(
        ["bash", "-c", f". {FUNCTIONS}\n{script}"],
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "FAKE_DOCKER_STATE": str(tmp_path / "state.json"),
            "FAKE_DOCKER_LOG": str(tmp_path / "docker.log"),
            "HOME": "/home/someone",
            "MOUNT_POLL_S": "0",
            **env,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )


def calls(tmp_path: Path) -> list[list[str]]:
    return [json.loads(line)["args"] for line in (tmp_path / "docker.log").read_text().splitlines()]


def container(cid: str, service: str, started: str, binds: list[str]) -> dict:
    return {"id": cid, "service": service, "started": started, "binds": binds}


def test_it_waits_until_a_bind_mount_shows_the_checkout(tmp_path: Path) -> None:
    result = bash(tmp_path, {"mounts_hidden_for": 3}, "wait_for_bind_mounts /home/someone/repo")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().isdigit()
    assert json.loads((tmp_path / "state.json").read_text())["mount_probes"] == 4


def test_it_gives_up_when_the_mounts_never_show(tmp_path: Path) -> None:
    result = bash(
        tmp_path, {"mounts_hidden_for": 10**6}, "wait_for_bind_mounts /r", MOUNT_WAIT_TIMEOUT_S="0"
    )

    assert result.returncode == 1


def test_only_containers_with_home_bind_mounts_started_too_early_are_picked(
    tmp_path: Path,
) -> None:
    state = {
        "containers": [
            container("a", "db", EARLY, ["/home/someone/stack/postgres-data"]),
            container("b", "watchdog", EARLY, ["/var/run/docker.sock"]),
            container("c", "file-catalog", LATER, ["/home/someone/stack/data"]),
            container("e", "extraction-svc", EARLY, ["/home/someone/stack/extraction-data"]),
        ]
    }

    result = bash(tmp_path, state, f"early_starters proj {epoch(READY)}")

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["db", "extraction-svc"]


def test_containers_with_windows_drive_bind_mounts_started_too_early_are_picked(
    tmp_path: Path,
) -> None:
    """The shared Hugging Face cache lives on a Windows drive (/mnt/e/...), which
    Docker Desktop reaches through this distro just like the home directory."""
    state = {
        "containers": [
            container("a", "asr-svc", EARLY, ["/mnt/e/huggingface"]),
            container("b", "llm-local", LATER, ["/mnt/e/huggingface"]),
            container("c", "watchdog", EARLY, ["/var/run/docker.sock"]),
        ]
    }

    result = bash(tmp_path, state, f"early_starters proj {epoch(READY)}")

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["asr-svc"]


def test_containers_started_hours_before_the_mounts_were_checked_are_picked(
    tmp_path: Path,
) -> None:
    """The first check of a boot may come long after Docker Desktop started
    them — a hand run in the afternoon found the morning's."""
    state = {"containers": [container("a", "db", EARLY, ["/home/someone/stack/postgres-data"])]}

    result = bash(tmp_path, state, f"early_starters proj {epoch('2026-09-30T20:18:12Z')}")

    assert result.stdout.split() == ["db"]


def test_the_early_starters_are_recreated_together(tmp_path: Path) -> None:
    state = {
        "containers": [
            container("a", "db", EARLY, ["/home/someone/stack/postgres-data"]),
            container("e", "stealth-browser", EARLY, ["/home/someone/stack/sb-data"]),
        ]
    }

    result = bash(tmp_path, state, f"recreate_early_starters proj {epoch(READY)}")

    assert result.returncode == 0, result.stderr
    recreated = [c for c in calls(tmp_path) if "--force-recreate" in c]
    assert recreated == [
        ["compose", "up", "-d", "--force-recreate", "--no-deps", "db", "stealth-browser"]
    ]


def test_nothing_is_recreated_when_nothing_started_early(tmp_path: Path) -> None:
    state = {"containers": [container("c", "file-catalog", LATER, ["/home/someone/stack/data"])]}

    result = bash(tmp_path, state, f"recreate_early_starters proj {epoch(READY)}")

    assert result.returncode == 0, result.stderr
    assert not any("--force-recreate" in c for c in calls(tmp_path))

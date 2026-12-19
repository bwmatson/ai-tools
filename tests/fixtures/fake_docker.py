#!/usr/bin/env python3
"""A stand-in for the `docker` CLI, for the boot and database-backup scripts.

It answers the handful of commands those scripts run from a JSON state file
(FAKE_DOCKER_STATE), updating it the way the real thing would change — a
recreated database container comes back on whichever cluster the state says
its data directory holds — and appends every invocation to FAKE_DOCKER_LOG.
"""

import json
import os
import sys
from pathlib import Path

STATE = Path(os.environ["FAKE_DOCKER_STATE"])
LOG = Path(os.environ["FAKE_DOCKER_LOG"])


def load() -> dict:
    return json.loads(STATE.read_text())


def save(state: dict) -> None:
    STATE.write_text(json.dumps(state))


def main(argv: list[str]) -> int:
    stdin = "" if sys.stdin.isatty() else sys.stdin.read()
    with LOG.open("a") as log:
        log.write(
            json.dumps({"args": argv, "stdin": stdin, "pgport": os.environ.get("PGPORT")}) + "\n"
        )
    state = load()

    # scripts/pg.sh's client container: `run --rm -i -e ... IMAGE TOOL ARGS`.
    tools = [a for a in argv if a in {"psql", "pg_dump", "pg_dumpall", "pg_isready"}]
    if argv[:1] == ["run"] and tools:
        rest = argv[argv.index(tools[0]) :]
        if rest[0] == "psql" and "-Atc" in rest:
            sql = rest[rest.index("-Atc") + 1]
            if "system_identifier" in sql:
                print(state["cluster"])
            elif "pg_database" in sql and "datname = '" in sql:
                name = sql.split("datname = '")[1].split("'")[0]
                if name in state.get("databases", ["hermes"]):
                    print(1)
            elif "pg_database" in sql:
                print("\n".join(state.get("databases", ["hermes"])))
        return 0

    if argv[:1] == ["run"]:
        probed = argv[-1]
        if probed.endswith("/PG_VERSION"):
            return 0 if state.get("host_has_cluster") else 1
        state["mount_probes"] = state.get("mount_probes", 0) + 1
        save(state)
        return 0 if state["mount_probes"] > state.get("mounts_hidden_for", 0) else 1

    if argv[:1] == ["inspect"] and "{{.State.Status}}" in argv[2] and "ExitCode" in argv[2]:
        print(state.get("container_state", "running, exit code 0"))
        return 0

    # scripts/deploy-blue-green.sh: the new container's log, and whether it is healthy.
    if argv[:1] == ["logs"]:
        lines = state.get("logs", [])
        tail = int(argv[argv.index("--tail") + 1]) if "--tail" in argv else len(lines)
        print("\n".join(lines[-tail:]))
        return 0

    if argv[:2] == ["compose", "build"] and state.get("build_fails"):
        print("failed to solve: build error", file=sys.stderr)
        return 1

    if argv[:1] == ["inspect"]:
        fmt, target = argv[2], argv[3]
        if "Health.Status" in fmt:
            print(state.get("health", "healthy"))
            return 0
        container = next(c for c in state.get("containers", []) if c["id"] == target)
        if ".Mounts" in fmt:
            for source in container.get("binds", []):
                print(source)
        elif "StartedAt" in fmt:
            print(container["started"])
        elif "compose.service" in fmt:
            print(container["service"])
        return 0

    if argv[:1] == ["ps"]:
        for container in state.get("containers", []):
            print(container["id"])
        return 0

    if argv[:1] == ["exec"]:
        rest = [a for a in argv[1:] if a != "-i"]
        tool = rest[1]
        if tool == "python3":
            return 1 if state.get("unhealthy") else 0
        if tool == "psql" and "-Atc" in rest:
            sql = rest[rest.index("-Atc") + 1]
            if "system_identifier" in sql:
                print(state["cluster"])
            elif "pg_relation_size" in sql:
                print(state["rows"])
            return 0
        if tool == "pg_restore":
            state["rows"] = state.get("rows_after_restore", 0)
            save(state)
            return 1 if state.get("restore_errors") else 0
        return 0

    if argv[:2] == ["compose", "up"] and "--force-recreate" in argv:
        recreated = argv[argv.index("--no-deps") + 1 :]
        if "db" in recreated and "after_recreate" in state:
            state.update(state["after_recreate"])
            save(state)
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

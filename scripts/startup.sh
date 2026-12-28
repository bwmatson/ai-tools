#!/bin/bash
# Brings ai-tools' docker-compose stack back online after a host/WSL restart —
# safe to run by hand, and meant to be run by a systemd user unit
# (ai-tools-docker-stack.service, After=/Wants= shared-infra-docker-stack.service,
# the way hermes-docker-stack.service is) once one is installed. Run
# ~/shared-infra/scripts/startup.sh first: it creates the `shared-infra` network.
#
# What a plain `restart: unless-stopped` can't cover on its own:
#   1. Docker Desktop's WSL socket integration isn't always mounted the instant
#      this distro's systemd starts — wait for it. Deliberately does NOT attempt
#      scripts/fix-docker-socket.sh's sudo-gated repair (no password in this
#      unattended context): if the socket never shows up this exits non-zero,
#      visible in `systemctl --user status`.
#   2. Docker Desktop starts `unless-stopped` containers before this distro's
#      files are visible to it, and those get empty stand-ins for their bind
#      mounts for as long as they live — here the Hugging Face cache, which
#      asr-svc would then download its models into again. This script waits for
#      the mounts and recreates what started too early (scripts/boot-mounts.sh).
#   3. The external `shared-infra` network must exist before `up -d`; compose
#      never creates an external network. Waited for, but never forever.
set -uo pipefail
cd "$(dirname "$0")/.."

DOCKER_WAIT_TIMEOUT_S=300
echo "$(date -u +%FT%TZ) waiting for docker.sock (up to ${DOCKER_WAIT_TIMEOUT_S}s)..."
elapsed=0
until [ -S /var/run/docker.sock ] && docker info >/dev/null 2>&1; do
  if [ "$elapsed" -ge "$DOCKER_WAIT_TIMEOUT_S" ]; then
    echo "$(date -u +%FT%TZ) docker.sock never became ready after ${DOCKER_WAIT_TIMEOUT_S}s" \
      "— Docker Desktop's WSL integration may be stuck; try scripts/fix-docker-socket.sh in ~/hermes manually." >&2
    exit 1
  fi
  sleep 5
  elapsed=$((elapsed + 5))
done
echo "$(date -u +%FT%TZ) docker is reachable"

# shellcheck source=boot-mounts.sh
. scripts/boot-mounts.sh
MOUNTS_READY_FILE="${XDG_RUNTIME_DIR:-/tmp}/ai-tools-mounts-ready"
if [ -s "$MOUNTS_READY_FILE" ]; then
  mounts_ready="$(cat "$MOUNTS_READY_FILE")"
else
  echo "$(date -u +%FT%TZ) waiting for bind mounts to show this checkout (up to ${MOUNT_WAIT_TIMEOUT_S}s)..."
  if ! mounts_ready="$(wait_for_bind_mounts "$PWD")"; then
    echo "$(date -u +%FT%TZ) a bind mount of $PWD still shows no files after ${MOUNT_WAIT_TIMEOUT_S}s" \
      "— starting anything now would run it on empty directories; restart Docker Desktop." >&2
    exit 1
  fi
  echo "$mounts_ready" > "$MOUNTS_READY_FILE"
fi
recreate_early_starters ai-tools "$mounts_ready"

NETWORK_WAIT_TIMEOUT_S=300
elapsed=0
until docker network inspect shared-infra >/dev/null 2>&1; do
  if [ "$elapsed" -ge "$NETWORK_WAIT_TIMEOUT_S" ]; then
    echo "$(date -u +%FT%TZ) the shared-infra network never appeared — run ~/shared-infra/scripts/startup.sh first." >&2
    exit 1
  fi
  sleep 5
  elapsed=$((elapsed + 5))
done

# object-detector's database on the server host. A failure here is reported and
# doesn't hold back the other tools.
if ! scripts/db-bootstrap.sh; then
  echo "$(date -u +%FT%TZ) ALERT database bootstrap failed — object-detector may not start" >&2
fi

# Idempotent — brings up every restart:unless-stopped service that hasn't
# already come back on its own, no-ops on the rest.
docker compose up -d

# object-detector's job worker (GPU work runs on the host, not in a container).
# A timer starts it only while a job is due.
if ! scripts/object-detector-ml.sh install-timer; then
  echo "$(date -u +%FT%TZ) ALERT object-detector's worker timer was not installed" >&2
fi

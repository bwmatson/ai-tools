#!/usr/bin/env bash
# Rebuilds and redeploys the docker-compose services whose app code lives in
# this repo. Every service here holds no in-process job state a restart would
# lose (asr-svc's sessions are short-lived streams; a restart ends them, and the
# client reconnects), so a plain rebuild+restart is the deploy.
#
# Docker images are built from source on each `docker compose up --build` (no
# CI/registry step) — run from a normal shell in this repo, with an SSH agent
# holding the `github-shared-infra` deploy key (the build fetches shared-infra's
# `shared` package over SSH).
#
#   scripts/deploy.sh             # every service below
#   scripts/deploy.sh asr-svc     # only the ones named
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

LOCAL_SERVICES=(asr-svc)

# Names on the command line narrow the deploy; anything else is refused rather
# than ignored.
if [ $# -gt 0 ]; then
  for name in "$@"; do
    if [[ " ${LOCAL_SERVICES[*]} " != *" $name "* ]]; then
      echo "!! $name is not deployed by this script — it deploys: ${LOCAL_SERVICES[*]}" >&2
      exit 2
    fi
  done
  SERVICES=("$@")
else
  SERVICES=("${LOCAL_SERVICES[@]}")
fi

selected() { [[ " ${SERVICES[*]} " == *" $1 "* ]]; }

# Strict "returns 2xx" check, from the host — every service here publishes a
# host port (this project's 7700-7799 block, ~/shared-infra/PORTS.md).
wait_for_ok() {
  local name="$1" url="$2" tries="${3:-30}"
  for _ in $(seq 1 "$tries"); do
    if curl -sf -o /dev/null "$url"; then
      echo "    $name is up."
      return 0
    fi
    sleep 1
  done
  echo "!! $name did not return a healthy response within ${tries}s — check: docker logs $name" >&2
  return 1
}

echo "==> Rebuilding and redeploying: ${SERVICES[*]}"
docker compose up -d --build "${SERVICES[@]}"

if selected asr-svc; then
  # A recreate on a warm model cache loads in well under a minute; the wait is
  # for the first start, which downloads the weights.
  echo "==> Waiting for asr-svc to come up"
  wait_for_ok asr-svc http://localhost:7700/health 300
fi

echo "==> Done."

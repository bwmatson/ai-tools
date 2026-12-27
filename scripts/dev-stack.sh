#!/usr/bin/env bash
# A disposable second copy of this stack, run from whatever checkout this script
# lives in (a worktree, typically), beside the live one and never touching it:
# compose project `ai-tools-dev`, host ports 7800-7899, attached to the network
# `shared-infra-dev`. docker-compose.dev.yml's header says what differs from the
# live stack and why; tests/test_dev_stack_config.py checks it.
#
#   scripts/dev-stack.sh up             # build, start, wait for health
#   scripts/dev-stack.sh test           # every member's `pytest -m e2e`, aimed at this stack
#   scripts/dev-stack.sh down [--purge] # containers; the model cache kept unless --purge
#   scripts/dev-stack.sh status
#
# Needs no shared-infra dev stack running: asr-svc has no consumer yet, and its
# only outbound edge is OTLP to the managed-services dev project's tempo on the
# server host (shared-infra's `dev-stack.sh up` starts that; without it traces are
# dropped and nothing else is affected).
#
# Environment:
#   AI_TOOLS_DEV_STACK_ENV   env file to read (default ~/ai-tools/.env — the live
#                            checkout's; its secrets are reused, state is not shared)
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

PROJECT=ai-tools-dev
# The dev counterpart of shared-infra's exported network; shared-infra's own
# dev-stack.sh creates and removes it, so this script only makes sure it exists.
NETWORK=shared-infra-dev
: "${AI_TOOLS_DEV_STACK_ENV:=$HOME/ai-tools/.env}"
# asr-svc, dev block (live 7700 -> dev 7800).
ASR_URL=http://127.0.0.1:7800
# Workspace members with live-stack tests. The same list is in pyproject.toml's
# `poe test` task and .github/workflows/ci.yml's test matrix — change them together.
TEST_MEMBERS=(asr-svc)
# The env file's credentials the live-stack tests read, exported to them
# (asr-svc's tests load the models themselves, at the revisions the service pins).
TEST_CREDENTIALS=(ASR_API_KEY ASR_MODEL_REVISION ASR_DIARIZER_REVISION)
# pytest's exit status when a run collects nothing — a member with no e2e tests.
PYTEST_NO_TESTS_COLLECTED=5

usage() {
  echo "usage: $0 up | test | down [--purge] | status" >&2
  exit 2
}

dc() {
  docker compose -p "$PROJECT" --env-file "$AI_TOOLS_DEV_STACK_ENV" \
    -f docker-compose.yml -f docker-compose.dev.yml "$@"
}

require_env_file() {
  if [ ! -f "$AI_TOOLS_DEV_STACK_ENV" ]; then
    echo "!! $AI_TOOLS_DEV_STACK_ENV not found — set AI_TOOLS_DEV_STACK_ENV to an env file (see .env.example)." >&2
    exit 1
  fi
}

env_value() {
  grep -m1 "^$1=" "$AI_TOOLS_DEV_STACK_ENV" 2>/dev/null | cut -d= -f2- || true
}

up() {
  require_env_file
  # asr-svc exits at start without these, and restarts forever.
  local var
  for var in ASR_API_KEY ASR_MODEL_REVISION ASR_DIARIZER_REVISION POSTGRES_PASSWORD; do
    if [ -z "$(env_value "$var")" ]; then
      echo "!! $var not set in $AI_TOOLS_DEV_STACK_ENV — refusing to proceed without it." >&2
      exit 1
    fi
  done
  docker network inspect "$NETWORK" >/dev/null 2>&1 || docker network create "$NETWORK"
  echo "==> Building and starting $PROJECT"
  dc up -d --build --wait --wait-timeout 600
  echo "==> $PROJECT is up."
  status
}

down() {
  local volumes=()
  case "${1:-}" in
    "") ;;
    --purge) volumes=(--volumes) ;;
    *) usage ;;
  esac
  # Tearing down needs no secrets: don't strand a dev stack because the live
  # .env moved.
  if [ ! -f "$AI_TOOLS_DEV_STACK_ENV" ]; then
    echo "    $AI_TOOLS_DEV_STACK_ENV not found — tearing down with an empty env file."
    AI_TOOLS_DEV_STACK_ENV="$(mktemp)"
    trap 'rm -f "$AI_TOOLS_DEV_STACK_ENV"' EXIT
  fi
  echo "==> Stopping $PROJECT"
  # --volumes (purge only) takes the project's named volumes: asr-svc's model
  # cache is one.
  dc --profile '*' down --remove-orphans ${volumes[@]+"${volumes[@]}"}
  if [ ${#volumes[@]} -eq 0 ]; then
    echo "    The model cache volume was kept (--purge to remove it)."
  fi
}

# Each member's live-stack tests, run the way `poe test` runs members — one at a
# time, each `--isolated` (see conftest.py) — with the dev stack's host URL and
# the env file's credentials in the environment. The tests default to the live
# stack's host port; these variables are what aim them here.
run_tests() {
  require_env_file
  local var value member rc failed=()
  for var in "${TEST_CREDENTIALS[@]}"; do
    value="$(env_value "$var")"
    if [ -z "$value" ]; then
      echo "!! $var not set in $AI_TOOLS_DEV_STACK_ENV — the e2e tests need it." >&2
      exit 1
    fi
    export "$var=$value"
  done
  export ASR_URL
  if [ -z "$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter status=running)" ]; then
    echo "!! $PROJECT isn't running — run scripts/dev-stack.sh up first." >&2
    exit 1
  fi
  for member in "${TEST_MEMBERS[@]}"; do
    echo "==> $member: pytest -m e2e"
    rc=0
    uv run --package "$member" --isolated pytest -m e2e "$member" || rc=$?
    if [ "$rc" -ne 0 ] && [ "$rc" -ne "$PYTEST_NO_TESTS_COLLECTED" ]; then
      failed+=("$member")
    fi
  done
  if [ "${#failed[@]}" -ne 0 ]; then
    echo "!! e2e tests failed for: ${failed[*]}" >&2
    exit 1
  fi
  echo "==> e2e tests passed against $PROJECT."
}

status() {
  docker ps -a --filter "label=com.docker.compose.project=$PROJECT" \
    --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
}

case "${1:-}" in
  up) up ;;
  test) run_tests ;;
  down) shift; down "$@" ;;
  status) status ;;
  *) usage ;;
esac

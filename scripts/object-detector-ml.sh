#!/usr/bin/env bash
# object-detector's worker: runs the app's queued jobs on this machine's GPU.
#
#   scripts/object-detector-ml.sh start | stop | status   in the background
#   scripts/object-detector-ml.sh worker                  in the foreground
#   scripts/object-detector-ml.sh release                 start the local LLM again
#                                                         after a killed run
set -euo pipefail
cd "$(dirname "$0")/.."

data=object-detector/data
pidfile=$data/worker.pid
export UV_PROJECT_ENVIRONMENT=$PWD/.venv-od-ml MLFLOW_DISABLE_AGENT_HINT=1
run=(uv run --frozen --package object-detector --extra ml object-detector-ml)

alive() { [[ -f $pidfile ]] && kill -0 "$(<"$pidfile")" 2>/dev/null; }

case "${1:-}" in
  start)
    mkdir -p "$data"
    if alive; then
      echo "worker already running (pid $(<"$pidfile"))"
    else
      uv sync -q --frozen --package object-detector --extra ml
      # The installed command itself, so the pid is the worker's.
      nohup "$UV_PROJECT_ENVIRONMENT/bin/object-detector-ml" worker >>"$data/worker.log" 2>&1 &
      echo $! >"$pidfile"
      echo "worker started (pid $!), log in $data/worker.log"
    fi
    ;;
  stop)
    if alive; then
      kill "$(<"$pidfile")"
      echo "worker stopping"
    fi
    rm -f "$pidfile"
    ;;
  status)
    if alive; then echo "running (pid $(<"$pidfile"))"; else echo "not running"; fi
    ;;
  worker | release) "${run[@]}" "$@" ;;
  *)
    echo "usage: $0 start|stop|status|worker|release" >&2
    exit 2
    ;;
esac

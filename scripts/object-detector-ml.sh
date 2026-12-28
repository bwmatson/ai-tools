#!/usr/bin/env bash
# object-detector's worker: runs the app's queued jobs on this machine's GPU.
#
#   scripts/object-detector-ml.sh start | stop | status   in the background
#   scripts/object-detector-ml.sh start-if-due            only if a job waits; the
#                                                         worker leaves when done
#   scripts/object-detector-ml.sh install-timer           run that every minute
#   scripts/object-detector-ml.sh remove-timer
#   scripts/object-detector-ml.sh worker                  in the foreground
set -euo pipefail
cd "$(dirname "$0")/.."

data=object-detector/data
pidfile=$data/worker.pid
export UV_PROJECT_ENVIRONMENT=$PWD/.venv-od-ml MLFLOW_DISABLE_AGENT_HINT=1
run=(uv run --frozen --package object-detector --extra ml object-detector-ml)

alive() { [[ -f $pidfile ]] && kill -0 "$(<"$pidfile")" 2>/dev/null; }

# Extra arguments go to the worker.
start() {
  mkdir -p "$data"
  if alive; then
    echo "worker already running (pid $(<"$pidfile"))"
  else
    uv sync -q --frozen --package object-detector --extra ml
    # The installed command itself, so the pid is the worker's.
    nohup "$UV_PROJECT_ENVIRONMENT/bin/object-detector-ml" worker "$@" >>"$data/worker.log" 2>&1 &
    echo $! >"$pidfile"
    echo "worker started (pid $!), log in $data/worker.log"
  fi
}

unit=object-detector-worker
units=${HOME:?}/.config/systemd/user

case "${1:-}" in
  start) start ;;
  start-if-due)
    alive && exit 0
    url=${OBJECT_DETECTOR_URL:-http://localhost:7730}
    # Nothing to do while the app is down.
    due=$(curl -sf -m 10 "$url/api/jobs/due") || exit 0
    [[ $due == '{"due":0}' ]] || start --until-idle
    ;;
  install-timer)
    mkdir -p "$units"
    cat >"$units/$unit.service" <<UNIT
[Unit]
Description=Start object-detector's worker when a job is due

[Service]
Type=oneshot
# Where uv, docker and nvidia-smi were found when this was installed.
Environment="PATH=$PATH"
ExecStart="$PWD/scripts/object-detector-ml.sh" start-if-due
# The worker it starts stays running after this finishes.
KillMode=process
UNIT
    cat >"$units/$unit.timer" <<UNIT
[Unit]
Description=Look for object-detector jobs every minute

[Timer]
OnStartupSec=1min
OnUnitActiveSec=1min
AccuracySec=10s

[Install]
WantedBy=timers.target
UNIT
    systemctl --user daemon-reload
    systemctl --user enable --now "$unit.timer"
    ;;
  remove-timer)
    systemctl --user disable --now "$unit.timer"
    rm -f "${units:?}/${unit:?}.service" "${units:?}/${unit:?}.timer"
    systemctl --user daemon-reload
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
  worker) "${run[@]}" "$@" ;;
  *)
    echo "usage: $0 start|start-if-due|stop|status|install-timer|remove-timer|worker" >&2
    exit 2
    ;;
esac

# Sourced by scripts/startup.sh. After a WSL restart Docker Desktop starts
# every `restart: unless-stopped` container before this distro's files are
# visible to it, and a bind mount whose source is not visible yet is served as
# an empty directory — for the whole life of that container, not just until
# the files appear. A database then initialises a new cluster, and other
# services run on empty data or config directories (2026-09-20, 2026-09-30).
#
# Two steps. Wait until a bind mount of this checkout shows its files to a new
# container. Then recreate every container of this project that has a bind
# mount from the home directory or a Windows drive (/mnt/<drive>, such as the
# shared Hugging Face cache) and started before that moment: those are the
# ones Docker Desktop started too early. Recreating one that was fine costs a
# restart; not recreating one that was not costs its data. The caller keeps
# the moment for the rest of the boot, so this happens once per boot.
#
# No lower bound such as the boot time: nothing started before this boot is
# still running, and WSL's `uptime -s` is not the boot time anyway — it moves
# forward by however long the VM was suspended, which once put it twenty
# minutes after the containers it was meant to catch.

# The canonical copy is shared-ops/shared_ops/scripts/boot-mounts.sh in
# github.com/bwmatson/shared-packages. Change it there, not in a copy. A copy is
# committed so that boot needs no Python; refresh it with
# `uv run python -m shared_ops sync <dir> boot-mounts.sh`.

MOUNT_WAIT_TIMEOUT_S="${MOUNT_WAIT_TIMEOUT_S:-300}"
MOUNT_POLL_S="${MOUNT_POLL_S:-5}"

# Prints the moment the checkout's files were first visible through a bind
# mount (epoch seconds), or returns 1 after MOUNT_WAIT_TIMEOUT_S.
wait_for_bind_mounts() {
  local checkout="$1" waited=0
  until docker run --rm --pull never -v "$checkout":/probe:ro busybox:latest \
    test -f /probe/docker-compose.yml >/dev/null 2>&1; do
    if [ "$waited" -ge "$MOUNT_WAIT_TIMEOUT_S" ]; then
      return 1
    fi
    sleep "$MOUNT_POLL_S"
    waited=$((waited + MOUNT_POLL_S))
  done
  date +%s
}

# The compose services of this project's running containers that bind-mount
# something under $HOME or /mnt and started before `before` (epoch seconds).
early_starters() {
  local project="$1" before="$2" id started at service
  for id in $(docker ps -q --filter "label=com.docker.compose.project=$project"); do
    docker inspect -f '{{range .Mounts}}{{if eq .Type "bind"}}{{.Source}}{{"\n"}}{{end}}{{end}}' "$id" |
      grep -q -e "^$HOME/" -e "^/mnt/" || continue
    started="$(docker inspect -f '{{.State.StartedAt}}' "$id")"
    at="$(date -d "$started" +%s 2>/dev/null)" || continue
    [ "$at" -lt "$before" ] || continue
    service="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.service"}}' "$id")"
    [ -n "$service" ] && echo "$service"
  done | sort -u
}

recreate_early_starters() {
  local project="$1" before="$2" services
  services="$(early_starters "$project" "$before" | tr '\n' ' ')"
  if [ -z "${services// /}" ]; then
    echo "$(date -u +%FT%TZ) no container started before its bind mounts were visible"
    return 0
  fi
  echo "$(date -u +%FT%TZ) started before their bind mounts were visible — recreating: $services"
  # shellcheck disable=SC2086  # a word list on purpose
  docker compose up -d --force-recreate --no-deps $services
}

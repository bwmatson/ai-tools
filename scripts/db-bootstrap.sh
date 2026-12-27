#!/usr/bin/env bash
# This project's share of the Postgres server's setup (the managed Postgres on
# pi-server), over the network: object-detector/db-bootstrap/. Idempotent.
#
#   scripts/db-bootstrap.sh
#
# From the environment or .env: MANAGED_SERVICES_HOST (or DB_HOST), DB_PORT,
# POSTGRES_USER, POSTGRES_PASSWORD. The client is a throwaway container, so
# nothing is installed here; the settings go to it by name, never on a command
# line.
set -euo pipefail
cd "$(dirname "$0")/.."

env_value() {
  if [ -n "${!1:-}" ]; then
    printf '%s' "${!1}"
  else
    grep -m1 "^$1=" .env 2>/dev/null | cut -d= -f2- || true
  fi
}

host="$(env_value DB_HOST)"
host="${host:-$(env_value MANAGED_SERVICES_HOST)}"
port="$(env_value DB_PORT)"
POSTGRES_PASSWORD="$(env_value POSTGRES_PASSWORD)"
POSTGRES_USER="$(env_value POSTGRES_USER)"
POSTGRES_USER="${POSTGRES_USER:-postgres}"
if [ -z "$host" ] || [ -z "$POSTGRES_PASSWORD" ]; then
  echo "!! MANAGED_SERVICES_HOST (or DB_HOST) and POSTGRES_PASSWORD must be set (env or .env)" >&2
  exit 1
fi
export POSTGRES_USER POSTGRES_PASSWORD
PGHOST="$host" PGPORT="${port:-5432}" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD" \
  docker run --rm -i -e PGHOST -e PGPORT -e PGUSER -e PGPASSWORD -e PGCONNECT_TIMEOUT=10 \
  -e POSTGRES_USER -e POSTGRES_PASSWORD \
  "${PG_CLIENT_IMAGE:-pgvector/pgvector:pg18}" bash -s < object-detector/db-bootstrap/01-objectdetector.sh
echo "object-detector's role and databases are in place"

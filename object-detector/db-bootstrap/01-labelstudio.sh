#!/usr/bin/env bash
# Label Studio's share of the Postgres server's setup: the `labelstudio` role and
# its database, plus a `labelstudio_dev` one for the dev stack. Label Studio
# migrates the tables itself when it starts. Applied over the network by
# scripts/db-bootstrap.sh; idempotent.
set -euo pipefail

: "${POSTGRES_USER:=postgres}" "${POSTGRES_PASSWORD:?}"

exists=$(psql -tA -U "$POSTGRES_USER" -d postgres -c "select 1 from pg_roles where rolname = 'labelstudio'")
verb=CREATE
[ "$exists" = "1" ] && verb=ALTER
# \getenv, not -v pw=...: the password stays off every command line.
psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres <<SQL
\\getenv pw POSTGRES_PASSWORD
$verb ROLE labelstudio LOGIN PASSWORD :'pw';
SQL

for database in labelstudio labelstudio_dev; do
  if [ "$(psql -tA -U "$POSTGRES_USER" -d postgres -c "select 1 from pg_database where datname = '$database'")" != "1" ]; then
    psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "create database $database owner labelstudio"
    echo "    created database $database"
  fi
done

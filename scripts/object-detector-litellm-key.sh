#!/usr/bin/env bash
# Mints object-detector's own key on shared-infra's LLM gateway, limited to the
# `local` and `modal` models, and puts it in .env. Only needed for tuning with
# those (claude -p needs no key). Does nothing if .env already has one.
set -euo pipefail
cd "$(dirname "$0")/.."

if grep -q '^OBJECT_DETECTOR_LITELLM_KEY=.' .env; then
  echo ".env already has a key"
  exit 0
fi
master=$(sed -n 's/^LITELLM_MASTER_KEY=//p' "${SHARED_INFRA_ENV:-$HOME/shared-infra/.env}")
[[ -n $master ]] || { echo "no LITELLM_MASTER_KEY in shared-infra/.env" >&2; exit 1; }
# The key goes in through stdin, so it never shows in the process list.
key=$(curl -fsS --config - <<CONFIG |
url = "${OBJECT_DETECTOR_LITELLM_ADMIN_URL:-http://localhost:7001}/key/generate"
header = "Authorization: Bearer $master"
header = "Content-Type: application/json"
data = "{\"key_alias\": \"object-detector\", \"models\": [\"local\", \"modal\"]}"
CONFIG
  python3 -c 'import json,sys; print(json.load(sys.stdin)["key"])')
sed -i '/^OBJECT_DETECTOR_LITELLM_KEY=/d' .env
# A file not ending in a newline would get the key glued onto its last setting.
[[ -z $(tail -c 1 .env) ]] || echo >>.env
printf 'OBJECT_DETECTOR_LITELLM_KEY=%s\n' "$key" >>.env
echo "key minted and added to .env"

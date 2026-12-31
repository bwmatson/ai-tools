#!/bin/bash
# Link `shared`, `shared-testing` and `shared-ops` to a local shared-packages
# checkout for live iteration, instead of bumping the pinned commit SHA on every
# edit. Editable installs into .venv only — pyproject.toml and uv.lock keep the pinned SHA.
#
#   scripts/dev-link-shared.sh                # link into the .venv as it is
#   scripts/dev-link-shared.sh --extra cpu    # `uv sync` with these arguments first
#
# The .venv is synced only when you pass arguments or it lacks the workspace (none
# yet, or a sync that failed), so the extras already in it (asr-svc's `cpu` torch)
# stay. While linked, use
# `uv run --no-sync <cmd>`: a plain `uv run` re-syncs to the pinned commit.
# Isolated runs (`poe test`) never see .venv: use scripts/dev-test-shared.sh.
# SHARED_PACKAGES_DIR says where the checkout is (default ../shared-packages).
# Run scripts/dev-unlink-shared.sh when done.
# `uv pip` follows an activated VIRTUAL_ENV (`uv sync` doesn't), hence --python .venv.
set -euo pipefail

cd "$(dirname "$0")/.."

SHARED_PACKAGES_DIR="${SHARED_PACKAGES_DIR:-../shared-packages}"
for dir in "$SHARED_PACKAGES_DIR"/{shared,shared-testing,shared-ops}; do
  if [ ! -d "$dir" ]; then
    echo "No checkout at $dir — set SHARED_PACKAGES_DIR if it's elsewhere." >&2
    exit 1
  fi
done

# A .venv directory alone proves nothing: a failed sync leaves an empty one.
synced() {
  local package
  for package in ai-tools-shared asr-svc object-detector shared; do
    uv pip show --python .venv "$package" >/dev/null 2>&1 || return 1
  done
}

if [ "$#" -gt 0 ] || ! synced; then
  uv sync --all-packages --group dev "$@"
fi
uv pip install --python .venv --no-deps \
  --editable "$SHARED_PACKAGES_DIR/shared" --editable "$SHARED_PACKAGES_DIR/shared-testing" \
  --editable "$SHARED_PACKAGES_DIR/shared-ops"

echo "Linked. Use 'uv run --no-sync <cmd>' while iterating — plain 'uv run' reverts this."
echo "Run scripts/dev-unlink-shared.sh when done."

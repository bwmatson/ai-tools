#!/bin/bash
# The Python tests `poe test` runs, against a local shared-packages checkout
# (SHARED_PACKAGES_DIR, default ../shared-packages) instead of the pinned
# commit. Each runs isolated as there, so .venv is neither used nor changed.
set -euo pipefail

cd "$(dirname "$0")/.."

SHARED_PACKAGES_DIR="${SHARED_PACKAGES_DIR:-../shared-packages}"
for dir in "$SHARED_PACKAGES_DIR"/{shared,shared-testing,shared-ops}; do
  if [ ! -d "$dir" ]; then
    echo "No checkout at $dir — set SHARED_PACKAGES_DIR if it's elsewhere." >&2
    exit 1
  fi
done
# Every member run loads the root conftest.py, which imports shared-testing.
local_testing=(--with-editable "$SHARED_PACKAGES_DIR/shared-testing")
local_shared=(--with-editable "$SHARED_PACKAGES_DIR/shared" "${local_testing[@]}")

uv run --package ai-tools-shared --isolated "${local_testing[@]}" pytest shared
uv run --package asr-svc --isolated "${local_shared[@]}" pytest asr-svc
uv run --package object-detector --isolated "${local_shared[@]}" pytest object-detector
uv run --frozen --isolated --only-group repo-tests \
  "${local_testing[@]}" --with-editable "$SHARED_PACKAGES_DIR/shared-ops" pytest tests

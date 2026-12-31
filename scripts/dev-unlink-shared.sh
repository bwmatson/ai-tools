#!/bin/bash
# Undo scripts/dev-link-shared.sh: put `shared` back to the commit pinned in
# pyproject.toml and remove shared-testing (only in the `repo-tests` group, which
# .venv doesn't hold). Nothing else in .venv is touched, so its extras stay.
# `uv pip` follows an activated VIRTUAL_ENV, hence --python .venv.
set -euo pipefail

cd "$(dirname "$0")/.."

rev="$(sed -n 's/^shared = .*rev = "\([0-9a-f]\{40\}\)".*/\1/p' pyproject.toml)"
if [ -z "$rev" ]; then
  echo "No pinned rev for 'shared' found in pyproject.toml." >&2
  exit 1
fi

uv pip install --python .venv --no-deps --reinstall-package shared \
  "shared @ git+https://github.com/bwmatson/shared-packages.git@${rev}#subdirectory=shared"
uv pip uninstall --python .venv shared-testing

echo "Unlinked — shared is back to its pinned commit."

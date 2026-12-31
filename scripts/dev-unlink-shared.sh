#!/bin/bash
# Undo scripts/dev-link-shared.sh: put `shared`, `shared-testing` and `shared-ops`
# back to the commit pinned in pyproject.toml. Nothing else in .venv is touched,
# so its extras stay.
# `uv pip` follows an activated VIRTUAL_ENV, hence --python .venv.
set -euo pipefail

cd "$(dirname "$0")/.."

rev="$(sed -n 's/^shared = .*rev = "\([0-9a-f]\{40\}\)".*/\1/p' pyproject.toml)"
if [ -z "$rev" ]; then
  echo "No pinned rev for 'shared' found in pyproject.toml." >&2
  exit 1
fi

repository="git+https://github.com/bwmatson/shared-packages.git@${rev}"
for package in shared shared-testing shared-ops; do
  uv pip install --python .venv --no-deps --reinstall-package "$package" \
    "$package @ ${repository}#subdirectory=${package}"
done

echo "Unlinked — the shared packages are back to their pinned commit."

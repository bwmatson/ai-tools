# ai-tools

Standalone AI services on this host's GPU. See [AGENTS.md](AGENTS.md) for the
layout, ports (7700–7799; dev 7800–7899) and conventions, and each service's own
README ([asr-svc](asr-svc/README.md), [object-detector](object-detector/README.md)).

## Working on the shared packages

`shared`, `shared-testing` and `shared-ops` come from
[shared-packages](https://github.com/bwmatson/shared-packages) at a pinned commit.
To move the pin, change `rev` in `[tool.uv.sources]` in `pyproject.toml` (the
three `shared*` entries, side by side), run `uv lock`, then refresh the committed
copy of `boot-mounts.sh` with
`uv run python -m shared_ops sync scripts boot-mounts.sh`
(`tests/test_boot_mounts.py` fails while it is stale). CI, the poe tasks and the
scripts read the pin from `pyproject.toml`.

To work against a local checkout without pushing it
(`SHARED_PACKAGES_DIR`, default `../shared-packages`):

```bash
scripts/dev-link-shared.sh      # editable installs in .venv; then `uv run --no-sync ...`
scripts/dev-test-shared.sh      # the Python tests of `poe test` against the checkout
scripts/dev-unlink-shared.sh    # back to the pinned commit
```

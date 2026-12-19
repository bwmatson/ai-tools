"""Guards the repo-root `pytest` invocation.

asr-svc owns a top-level `src` package, and any member added later may too.
With them installed in the one root `.venv`, one member's tests can resolve
another member's `src`. A bare `pytest` typed at the repo root — no explicit
path, invoked from the root itself — can't safely collect across members, so it
refuses instead of producing a wall of import errors. Anything with an explicit
path (`pytest shared`, `poe test`'s per-member runs) or a cwd inside a member
(CI's per-member job) bypasses this entirely.
"""

import pytest

_MESSAGE = (
    "Bare `pytest` at the ai-tools root does not run tests: workspace members "
    "share one .venv and may each own a top-level `src` package, so collecting "
    "across members resolves the wrong one. Run `poe test` for the whole suite "
    "(matches CI, one member at a time), or `pytest <member>` / "
    "`cd <member> && pytest` for a single member."
)


def pytest_collection(session: pytest.Session) -> object:
    invocation = session.config.invocation_params
    explicit_paths = [arg for arg in invocation.args if not arg.startswith("-")]
    if explicit_paths or invocation.dir != session.config.rootpath:
        return None
    pytest.exit(_MESSAGE, returncode=1)

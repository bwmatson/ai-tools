"""`scripts/boot-mounts.sh` is a committed copy of shared-ops' script, which
tests its behaviour; this checks the copy is current."""

from pathlib import Path

from shared_ops import assert_script_current

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def test_the_committed_script_is_current() -> None:
    assert_script_current(SCRIPTS / "boot-mounts.sh")

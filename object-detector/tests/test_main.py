from pathlib import Path

import pytest
from src.main import warn_about_exclusions
from src.settings import Settings


def test_an_excluded_folder_that_does_not_exist_is_reported(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "kept").mkdir()
    settings = Settings(images_root=tmp_path, excluded_folders="kept, keptOTHER=1")

    warn_about_exclusions(settings)

    assert [record.args for record in caplog.records] == [("keptOTHER=1",)]

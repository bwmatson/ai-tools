"""Writing boxes to the files in the photos' folders. The worker does it, between
jobs and while one runs, because the app may only read the drives."""

from src import annotation_files, folders
from src.ml.api import Api
from src.ml.settings import MlSettings
from src.models import FileReport, FileWork


def write_one(root: folders.Root, work: FileWork) -> list[FileReport]:
    """Bring one project's files up to date, and say how it went for each photo."""
    problems: dict[int, str] = {}
    failed = None
    try:
        problems = annotation_files.write(root, work)
    except annotation_files.FileProblem as error:
        failed = str(error)
    except (folders.OutsideRoot, OSError) as error:
        failed = f"{type(error).__name__}: {error}"
    if failed:
        print(f"files of project {work.project_id} not written: {failed}", flush=True)
    # A photo's own problem is for a person, so only `failed` is tried again.
    return [
        FileReport(
            image_id=item.image_id,
            revision=item.revision,
            written=not failed,
            error=failed or problems.get(item.image_id),
        )
        for item in work.items
    ]


def write_files(settings: MlSettings, api: Api) -> bool:
    """Write what the files are behind on. True if there was anything."""
    root = folders.Root(path=settings.images_root, excluded=settings.excluded)
    work = api.files_behind()
    for one in work:
        api.files_written(write_one(root, one))
    return bool(work)

"""`object-detector-ml`: the worker that runs queued jobs."""

import argparse
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from src.ml.api import Api
from src.ml.filing import write_files
from src.ml.gpu import Gpu, GpuBusyError
from src.ml.settings import MlSettings
from src.models import Embedder, Finder, Job, JobStatus, JobUpdate

IDLE_SECONDS = 3
# What a stopped job gets to give its GPU lease back, before it is killed.
STOP_SECONDS = 30
# After writing files a worker the timer started stays this long: a person is
# labelling, and the next photo's files needn't wait for the timer.
STAY_SECONDS = 600


def make_gpu(settings: MlSettings) -> Gpu:
    return Gpu(settings.broker_url, settings.broker_key.get_secret_value(), settings.data_dir)


def run_job(settings: MlSettings, job_id: int) -> None:
    from src.ml.jobs import Context, run

    api = Api(settings.api_url)
    context = Context(settings=settings, api=api, gpu=make_gpu(settings), job=api.job(job_id))
    try:
        result = run(context)
    except GpuBusyError as error:
        # Not a failure: it goes back in the queue to try again.
        waiting = JobUpdate(
            status=JobStatus.QUEUED,
            message=f"waiting for the GPU: {error}"[:2000],
            retry_after_seconds=settings.retry_seconds,
        )
        api.update_job(job_id, waiting)
        print(waiting.message, flush=True)
        return
    except BaseException as error:
        message = f"{type(error).__name__}: {error}"[:2000]
        api.update_job(job_id, JobUpdate(status=JobStatus.FAILED, message=message))
        raise
    api.update_job(job_id, JobUpdate(status=JobStatus.DONE, message="done", result=result))


def _stop(*_: object) -> None:
    raise KeyboardInterrupt


def stop(child: subprocess.Popen) -> None:
    # Lets it give its lease back. Not SIGINT: a worker started in the background
    # hands its children that one ignored.
    child.send_signal(signal.SIGTERM)
    try:
        child.wait(timeout=STOP_SECONDS)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def _cancelled(api: Api, job_id: int, meanwhile: Callable[[], object]) -> bool:
    """Has the job been stopped? If not, `meanwhile` is done."""
    try:
        cancelled = api.job(job_id).status == JobStatus.CANCELLED
        if not cancelled:
            meanwhile()
    except Exception:  # the app may be restarting
        return False
    return cancelled


def wait_for(
    child: subprocess.Popen, api: Api, job_id: int, meanwhile: Callable[[], object] = lambda: None
) -> int:
    """The job process's exit code; it is stopped if the job has been. `meanwhile` is
    done every few seconds."""
    while True:
        try:
            return child.wait(timeout=IDLE_SECONDS)
        except subprocess.TimeoutExpired:
            if _cancelled(api, job_id, meanwhile):
                print(f"job {job_id}: stopping", flush=True)
                stop(child)
                return child.returncode


class _Files:
    """Writing the files the app asks for, between and during jobs."""

    def __init__(self, settings: MlSettings, api: Api) -> None:
        self.settings, self.api = settings, api
        # An idle worker that is to leave stays until then.
        self.stay_until = 0.0

    def write(self) -> None:
        """Never keeps a job waiting: what fails here is tried again."""
        try:
            if write_files(self.settings, self.api):
                self.stay_until = time.monotonic() + STAY_SECONDS
        except Exception as error:
            print(f"files not written: {error}", flush=True)


def _fail_interrupted(api: Api) -> None:
    """Jobs still marked running are of a worker that is gone."""
    for job in api.jobs():
        if job.status == JobStatus.RUNNING:
            failed = JobUpdate(status=JobStatus.FAILED, message="the worker was restarted")
            api.update_job(job.id, failed)


def _run_claimed(api: Api, job: Job, logs: Path, meanwhile: Callable[[], object]) -> None:
    """Run a claimed job in a process of its own, failing it if that dies."""
    print(f"job {job.id}: {job.kind}", flush=True)
    with open(logs / f"{job.id}.log", "w") as log:
        child = subprocess.Popen(
            [sys.executable, "-m", "src.ml.main", "job", str(job.id)],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            code = wait_for(child, api, job.id, meanwhile)
        except KeyboardInterrupt:
            stop(child)
            raise
    if code and api.job(job.id).status == JobStatus.RUNNING:
        message = f"the job's process ended with {code}; see data/jobs/{job.id}.log"
        api.update_job(job.id, JobUpdate(status=JobStatus.FAILED, message=message))


def worker(settings: MlSettings, until_idle: bool = False) -> None:
    """Run queued jobs and write files; with `until_idle`, leave when there is neither."""
    api = Api(settings.api_url)
    signal.signal(signal.SIGTERM, _stop)
    logs = settings.data_dir / "jobs"
    logs.mkdir(parents=True, exist_ok=True)
    _fail_interrupted(api)
    print("worker ready", flush=True)
    files = _Files(settings, api)

    while True:
        files.write()
        try:
            job = api.claim()
        except Exception as error:  # the app may be restarting
            print(f"waiting for {settings.api_url}: {error}", flush=True)
            time.sleep(10)
            continue
        if job:
            _run_claimed(api, job, logs, files.write)
        elif until_idle and time.monotonic() >= files.stay_until:
            print("nothing due: stopping", flush=True)
            return
        else:
            time.sleep(IDLE_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser(prog="object-detector-ml")
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("worker", help="run queued jobs until stopped")
    runner.add_argument("--until-idle", action="store_true", help="leave when nothing is due")
    job = commands.add_parser("job", help="run one claimed job (the worker does this)")
    job.add_argument("id", type=int)
    benchmark = commands.add_parser(
        "benchmark", help="compare models on a project's own labels; changes nothing"
    )
    benchmark.add_argument("--project", type=int, required=True)
    benchmark.add_argument("--finder", action="append", type=Finder, choices=list(Finder))
    benchmark.add_argument("--embedder", action="append", type=Embedder, choices=list(Embedder))
    benchmark.add_argument("--photos", type=int, default=1000, help="at most this many")
    args = parser.parse_args()
    settings = MlSettings()
    if args.command == "worker":
        worker(settings, args.until_idle)
    elif args.command == "benchmark":
        from src.ml.benchmark import run

        if not args.finder and not args.embedder:
            parser.error("name a --finder or an --embedder to measure")
        signal.signal(signal.SIGTERM, _stop)
        finders, embedders = args.finder or [], args.embedder or []
        run(settings, make_gpu(settings), args.project, finders, embedders, args.photos)
    else:
        signal.signal(signal.SIGTERM, _stop)
        run_job(settings, args.id)


if __name__ == "__main__":
    main()

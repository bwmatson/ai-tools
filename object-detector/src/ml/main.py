"""`object-detector-ml`: the worker that runs queued jobs."""

import argparse
import signal
import subprocess
import sys
import time

from src.ml.api import Api
from src.ml.gpu import Gpu, GpuBusyError
from src.ml.settings import MlSettings
from src.models import JobStatus, JobUpdate

IDLE_SECONDS = 3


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


def worker(settings: MlSettings, until_idle: bool = False) -> None:
    """Run queued jobs; with `until_idle`, leave when none is due."""
    api = Api(settings.api_url)
    signal.signal(signal.SIGTERM, _stop)
    logs = settings.data_dir / "jobs"
    logs.mkdir(parents=True, exist_ok=True)
    for job in api.jobs():
        if job.status == JobStatus.RUNNING:
            failed = JobUpdate(status=JobStatus.FAILED, message="the worker was restarted")
            api.update_job(job.id, failed)
    print("worker ready", flush=True)
    while True:
        try:
            job = api.claim()
        except Exception as error:  # the app may be restarting
            print(f"waiting for {settings.api_url}: {error}", flush=True)
            time.sleep(10)
            continue
        if not job:
            if until_idle:
                print("nothing due: stopping", flush=True)
                return
            time.sleep(IDLE_SECONDS)
            continue
        print(f"job {job.id}: {job.kind}", flush=True)
        with open(logs / f"{job.id}.log", "w") as log:
            child = subprocess.Popen(
                [sys.executable, "-m", "src.ml.main", "job", str(job.id)],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                code = child.wait()
            except KeyboardInterrupt:
                child.send_signal(signal.SIGINT)  # lets it give its lease back
                child.wait()
                raise
        if code and api.job(job.id).status == JobStatus.RUNNING:
            message = f"the job's process ended with {code}; see data/jobs/{job.id}.log"
            api.update_job(job.id, JobUpdate(status=JobStatus.FAILED, message=message))


def main() -> None:
    parser = argparse.ArgumentParser(prog="object-detector-ml")
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("worker", help="run queued jobs until stopped")
    runner.add_argument("--until-idle", action="store_true", help="leave when nothing is due")
    job = commands.add_parser("job", help="run one claimed job (the worker does this)")
    job.add_argument("id", type=int)
    args = parser.parse_args()
    settings = MlSettings()
    if args.command == "worker":
        worker(settings, args.until_idle)
    else:
        signal.signal(signal.SIGTERM, _stop)
        run_job(settings, args.id)


if __name__ == "__main__":
    main()

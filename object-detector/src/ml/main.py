"""`object-detector-ml`: the worker that runs queued jobs, and GPU guard commands."""

import argparse
import signal
import subprocess
import sys
import time

from src.ml.api import Api
from src.ml.guard import Guard
from src.ml.settings import MlSettings
from src.models import JobStatus, JobUpdate

IDLE_SECONDS = 3
RELEASE_RETRY_SECONDS = 60


def make_guard(settings: MlSettings) -> Guard:
    return Guard(settings.llm_container, settings.data_dir, settings.quiet_seconds)


def run_job(settings: MlSettings, job_id: int) -> None:
    from src.ml.jobs import Context, run

    api = Api(settings.api_url)
    context = Context(settings=settings, api=api, guard=make_guard(settings), job=api.job(job_id))
    try:
        result = run(context)
    except BaseException as error:
        message = f"{type(error).__name__}: {error}"[:2000]
        api.update_job(job_id, JobUpdate(status=JobStatus.FAILED, message=message))
        raise
    api.update_job(job_id, JobUpdate(status=JobStatus.DONE, message="done", result=result))


def _stop(*_: object) -> None:
    raise KeyboardInterrupt


def worker(settings: MlSettings) -> None:
    api = Api(settings.api_url)
    signal.signal(signal.SIGTERM, _stop)
    logs = settings.data_dir / "jobs"
    logs.mkdir(parents=True, exist_ok=True)
    guard = make_guard(settings)
    guard.try_release()  # a killed run may have left the LLM stopped
    tried = time.monotonic()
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
            if guard.state.exists() and time.monotonic() - tried >= RELEASE_RETRY_SECONDS:
                guard.try_release()
                tried = time.monotonic()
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
                child.send_signal(signal.SIGINT)  # lets it start the LLM again
                child.wait()
                raise
        if code and api.job(job.id).status == JobStatus.RUNNING:
            message = f"the job's process ended with {code}; see data/jobs/{job.id}.log"
            api.update_job(job.id, JobUpdate(status=JobStatus.FAILED, message=message))


def main() -> None:
    parser = argparse.ArgumentParser(prog="object-detector-ml")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("worker", help="run queued jobs until stopped")
    commands.add_parser("release", help="start the local LLM again if a killed run left it stopped")
    job = commands.add_parser("job", help="run one claimed job (the worker does this)")
    job.add_argument("id", type=int)
    args = parser.parse_args()
    settings = MlSettings()
    if args.command == "worker":
        worker(settings)
    elif args.command == "release":
        make_guard(settings).release()
    else:
        signal.signal(signal.SIGTERM, _stop)
        run_job(settings, args.id)


if __name__ == "__main__":
    main()

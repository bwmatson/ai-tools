import argparse
import json
import math
import sys
import urllib.error
import urllib.request
from pathlib import Path

from ai_tools_shared.models.asr import ModelInfo, ModelList
from pydantic import ValidationError

from .clients.stream import Clock, Sleep
from .config import Config, ConfigError, load_config
from .datasets.access import AccessCheck, InaccessibleDataset, check_access
from .datasets.hub import Hub, HuggingFaceHub
from .report.limits import merge_limits
from .report.model import ReportModel
from .report.summary import render_summary
from .run import MAX_UNCONFIRMED_AUDIO_MIN, make_plan, run_measurements
from .settings import Settings

DEFAULT_CONFIG = Path(__file__).resolve().parent / "config.toml"
DEFAULT_LIMITS_DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "asr-known-limits.md"

DEFAULT_PROFILE = "quick"

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_SERVICE = 3
EXIT_DATASET = 4

TIMEOUT_S = 10.0


class ServiceError(Exception):
    """The service cannot be used; the message is what the person reads."""


def _get(settings: Settings, path: str, headers: dict[str, str]) -> tuple[int, bytes]:
    request = urllib.request.Request(settings.url.rstrip("/") + path, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except OSError as error:
        raise ServiceError(
            f"cannot reach the service at {settings.url} ({type(error).__name__}); "
            "check ASR_EVAL_URL and that the service is up"
        ) from None


def preflight(settings: Settings) -> list[ModelInfo]:
    """`/health`, then `/v1/models` with the key; the pinned models, or a ServiceError."""
    status, _ = _get(settings, "/health", {})
    if status == 503:
        raise ServiceError(f"the service at {settings.url} is up but its models are still loading")
    if status != 200:
        raise ServiceError(
            f"the service at {settings.url} answered {status} on /health; check ASR_EVAL_URL"
        )
    status, body = _get(settings, "/v1/models", {"X-Api-Key": settings.api_key or ""})
    if status in (401, 403):
        raise ServiceError("the service rejected ASR_EVAL_API_KEY")
    if status != 200:
        raise ServiceError(f"the service answered {status} on /v1/models")
    try:
        return ModelList.model_validate(json.loads(body)).data
    except ValueError:  # JSONDecodeError and pydantic's ValidationError
        raise ServiceError(
            f"the service at {settings.url} answered /v1/models with something that is not "
            "a model list; check ASR_EVAL_URL"
        ) from None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eval")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="ask the service for its models")
    run = commands.add_parser("run", help="measure the service")
    run.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    run.add_argument("--profile")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--yes", action="store_true")
    run.add_argument("--pace", type=float, default=1.0)
    run.add_argument("--skip-inaccessible", action="store_true")
    run.add_argument("--include-unverified", action="store_true")
    limits = commands.add_parser("limits", help="fill the known-limits document from a report")
    limits.add_argument("--run", type=Path, required=True)
    limits.add_argument("--write", action="store_true")
    limits.add_argument("--document", type=Path, default=DEFAULT_LIMITS_DOCUMENT)
    return parser


def main(
    argv: list[str] | None = None,
    *,
    hub: Hub | None = None,
    clock: Clock | None = None,
    sleep: Sleep | None = None,
) -> int:
    """`python -m eval run|check|limits`; returns the exit code (2 config, 3 service, 4 dataset).
    `hub` stands in for the Hugging Face hub; None means the real one. `clock` and `sleep`
    pace the stream and time the routes; None means the real ones."""
    args = _parser().parse_args(argv)
    command = args.command

    if command == "limits":
        return _limits(args)
    if command == "run" and not (math.isfinite(args.pace) and args.pace > 0):
        print("bad configuration: --pace must be a number above 0", file=sys.stderr)
        return EXIT_CONFIG
    try:
        settings = Settings()
    except ValidationError as error:
        fields = ", ".join(
            str(".".join(map(str, e["loc"]))) + ": " + e["msg"] for e in error.errors()
        )
        print(f"bad configuration ({fields})", file=sys.stderr)
        return EXIT_CONFIG
    try:
        models = preflight(settings)
    except ServiceError as error:
        print(str(error), file=sys.stderr)
        return EXIT_SERVICE
    if command == "check":
        for model in models:
            print(f"{model.id} {model.revision}")
        return EXIT_OK
    return _measure(args, settings, models, hub, clock, sleep)


def _measure(
    args: argparse.Namespace,
    settings: Settings,
    models: list[ModelInfo],
    hub: Hub | None,
    clock: Clock | None,
    sleep: Sleep | None,
) -> int:
    """`run`, once the service has answered: the config and the datasets' access."""
    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(f"bad configuration: {error}", file=sys.stderr)
        return EXIT_CONFIG
    hub = hub or HuggingFaceHub()
    try:
        access = check_access(
            config.datasets,
            hub,
            settings.hf_token,
            skip_inaccessible=args.skip_inaccessible,
            include_unverified=args.include_unverified,
        )
    except InaccessibleDataset as error:
        print(str(error), file=sys.stderr)
        return EXIT_DATASET
    return _run(args, config, settings, models, hub, access, clock, sleep)


def _limits(args: argparse.Namespace) -> int:
    try:
        report = ReportModel.model_validate_json((args.run / "report.json").read_text())
    except (OSError, ValueError) as error:
        print(f"cannot read a report in {args.run}: {error}", file=sys.stderr)
        return EXIT_CONFIG
    current = args.document.read_text() if args.document.exists() else ""
    merged = merge_limits(current, report)
    if args.write:
        args.document.parent.mkdir(parents=True, exist_ok=True)
        args.document.write_text(merged)
    else:
        print(merged, end="")
    return EXIT_OK


def _run(
    args: argparse.Namespace,
    config: Config,
    settings: Settings,
    models: list[ModelInfo],
    hub: Hub,
    access: AccessCheck,
    clock: Clock | None,
    sleep: Sleep | None,
) -> int:
    name = args.profile or DEFAULT_PROFILE
    if name not in config.profiles:
        print(f"bad configuration: no profile {name!r} in the config", file=sys.stderr)
        return EXIT_CONFIG
    plan = make_plan(access.usable, config.profiles[name], args.pace)
    for notice in access.not_run:
        print(notice.reason, file=sys.stderr)
    print(plan.render(), end="")
    if args.dry_run:
        return EXIT_OK
    if plan.audio_minutes > MAX_UNCONFIRMED_AUDIO_MIN and not args.yes:
        print(
            f"the plan is {plan.audio_minutes:.1f} minutes of audio, over "
            f"{MAX_UNCONFIRMED_AUDIO_MIN:g}; pass --yes to run it",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    report = run_measurements(
        config,
        access.usable,
        name,
        hub,
        settings,
        models,
        access.not_run,
        args.pace,
        clock=clock,
        sleep=sleep,
    )
    run_dir = settings.results_dir / report.run_id
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(report.model_dump_json(indent=2))
    (run_dir / "summary.md").write_text(render_summary(report))
    print(f"wrote {run_dir}")
    return EXIT_OK

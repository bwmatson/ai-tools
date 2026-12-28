"""AIDE, tuning the training settings on a snapshot, then a real run with the best."""

import os
import time
from types import SimpleNamespace

from src.ml import dataset
from src.ml.jobs import Context, take_snapshot, train_and_register
from src.ml.tune import backends, sandbox
from src.models import Backend, TrainParams, TuneParams

PROVIDER = "object-detector"
# How long the LLM must have been idle before retaking the GPU between rounds of a local run.
BETWEEN_ROUNDS_QUIET = 30

TASK = """Find the training settings that give an RF-DETR object detector the highest
validation mAP50-95 on a small custom dataset ({train} training and {valid} validation
photos; classes: {classes}). The GPU is an RTX 3090 (24 GB). One trial must finish
within {minutes} minutes.

Your script must only choose settings and call the provided module, once:

    import harness
    harness.run(variant="medium", epochs=30, batch_size=4, grad_accum_steps=4,
                lr=1e-4, lr_encoder=1.5e-4, weight_decay=1e-4)

variant is "nano", "small" or "medium". Ranges: epochs 1-300, batch_size 1-32,
grad_accum_steps 1-32, lr and lr_encoder in (0, 0.01], weight_decay 0-0.1.
Do not load data, write a model, install anything or write a submission file.
The metric is computed outside your script; higher is better."""


def summary(trial: sandbox.Trial) -> str:
    """One line for the job's page, while the run is still going."""
    if trial.score is None or trial.settings is None:
        return f"failed: {trial.error}"[:500]
    used = ", ".join(f"{name} {value}" for name, value in trial.settings.model_dump().items())
    return f"scored {trial.score:.3f} with {used}"


def _agent(context: Context, params: TuneParams, task: str, work):
    import aide.backend
    from aide.agent import Agent
    from aide.journal import Journal

    def query(system_message, user_message, func_spec=None, **_):
        if params.backend == Backend.LOCAL:
            context.gpu.wait_for_llm()  # the model writing the scripts is on this GPU
        prompt = "\n\n".join(filter(None, [system_message, user_message]))
        started = time.monotonic()
        schema = func_spec.json_schema if func_spec else None
        reply = backends.ask(context.settings, params.backend, prompt, schema)
        return reply, time.monotonic() - started, 0, 0, {}

    aide.backend.provider_to_query_func[PROVIDER] = query
    stage = SimpleNamespace(
        model=params.backend.value,
        provider=PROVIDER,
        temp=None,
        max_tokens=None,
        reasoning_effort=None,
    )
    cfg = SimpleNamespace(
        agent=SimpleNamespace(
            steps=params.steps,
            k_fold_validation=1,
            expose_prediction=False,
            data_preview=False,
            code=stage,
            feedback=stage,
            search=SimpleNamespace(max_debug_depth=3, debug_prob=0.5, num_drafts=2),
        ),
        exec=SimpleNamespace(timeout=params.timeout_minutes * 60),
        workspace_dir=work,
    )
    return Agent(task_desc=task, cfg=cfg, journal=Journal())


def search(context: Context, params: TuneParams, snapshot: dataset.Snapshot) -> list[dict]:
    """AIDE's rounds; each trial's settings and host-computed score."""
    from aide.interpreter import ExecutionResult
    from aide.utils.metric import MetricValue, WorstMetricValue

    base = context.settings.data_dir / "tune" / str(context.job.id)
    (base / "workspace").mkdir(parents=True, exist_ok=True)
    weights = context.settings.data_dir / "weights"
    task = TASK.format(
        train=snapshot.counts[dataset.Split.TRAIN],
        valid=snapshot.counts[dataset.Split.VALID],
        classes=", ".join(snapshot.classes),
        minutes=params.timeout_minutes,
    )
    agent = _agent(context, params, task, base / "workspace")
    trials: list[sandbox.Trial] = []

    def execute(code: str, reset_session: bool = True) -> ExecutionResult:
        quiet = BETWEEN_ROUNDS_QUIET if trials else None
        context.gpu.acquire(context.settings.train_free_mib, quiet_seconds=quiet)
        # The final training run counts as one step more than the trials.
        context.say(
            f"trial {len(trials) + 1} of {params.steps} is training",
            len(trials) / (params.steps + 1),
        )
        trial = sandbox.run(
            code,
            snapshot,
            base / f"trial-{len(trials) + 1}",
            weights,
            params.timeout_minutes * 60,
            f"{os.getuid()}:{os.getgid()}",
        )
        trials.append(trial)
        context.say(f"trial {len(trials)} {summary(trial)}")
        verdict = (
            f"\nValidation mAP50-95 (computed by the harness): {trial.score:.4f}"
            if trial.score is not None
            else f"\nThe trial failed: {trial.error}"
        )
        return ExecutionResult(
            term_out=[trial.output, verdict],
            exec_time=trial.seconds,
            exc_type=None if trial.error is None else "TrialFailed",
        )

    for _ in range(params.steps):
        agent.step(execute)
        # The score is the harness's, whatever the reviewing model made of the log.
        node, trial = agent.journal.nodes[-1], trials[-1]
        node.is_buggy = trial.score is None
        node.metric = (
            WorstMetricValue() if node.is_buggy else MetricValue(trial.score, maximize=True)
        )
    return [t.model_dump(mode="json", exclude={"output"}) for t in trials]


def tune(context: Context, params: TuneParams) -> dict:
    from src.ml import detector
    from src.ml.registry import Registry

    snapshot = take_snapshot(context, params.project_id)
    registry = Registry(context.settings.tracking_uri)
    context.say("building the sandbox image (slow the first time)")
    sandbox.build()
    detector.fetch_weights(context.settings.data_dir)
    trials = search(context, params, snapshot)
    registry.log_trials(params.project_id, trials)

    scored = [t for t in trials if t["score"] is not None]
    if not scored:
        raise RuntimeError(f"no trial produced a score; last error: {trials[-1]['error']}")
    best = max(scored, key=lambda t: t["score"])
    settings = TrainParams.model_validate(best["settings"])
    context.say(f"best trial scored {best['score']:.4f}; training with its settings")
    context.gpu.acquire(context.settings.train_free_mib, quiet_seconds=BETWEEN_ROUNDS_QUIET)
    result = train_and_register(context, params.project_id, settings, snapshot)
    return {**result, "trials": trials, "settings": best["settings"]}

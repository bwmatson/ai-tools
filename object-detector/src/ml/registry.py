"""Runs and model versions in MLflow. A person moves the `champion` alias."""

import json
import subprocess
from pathlib import Path

from pydantic import BaseModel, ConfigDict

EXPERIMENT = "object-detector"
CHAMPION = "champion"
ARTIFACTS = "model"
META = "meta.json"


class Version(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    version: str
    run_id: str


class Fetched(BaseModel):
    """A version's files, on this machine."""

    model_config = ConfigDict(frozen=True)

    checkpoint: Path
    classes: list[str]
    # The confidence each class is best used at; empty for versions made before
    # these were kept, or trained on too few photos to tell.
    thresholds: dict[str, float] = {}


def model_name(project_id: int) -> str:
    return f"object-detector-project-{project_id}"


def git_commit() -> str:
    command = ["git", "-C", str(Path(__file__).parent), "rev-parse", "HEAD"]
    return subprocess.run(command, capture_output=True, text=True).stdout.strip() or "unknown"


class Registry:
    def __init__(self, uri: str) -> None:
        import mlflow

        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(EXPERIMENT)
        self.mlflow = mlflow
        self.client = mlflow.MlflowClient()

    def record(
        self,
        project_id: int,
        classes: list[str],
        params: dict,
        epochs: dict[int, dict[str, float]],
        final: dict[str, float],
        checkpoint: Path,
        thresholds: dict[str, float],
    ) -> Version:
        """Log one training run and register its checkpoint as a new version."""
        name = model_name(project_id)
        with self.mlflow.start_run(run_name=f"train-{name}") as run:
            self.mlflow.log_params({**params, "git_commit": git_commit()})
            for epoch, values in epochs.items():
                safe = {k.replace(":", "_").replace("@", "_at_"): v for k, v in values.items()}
                self.mlflow.log_metrics(safe, step=epoch)
            self.mlflow.log_metrics(final)
            self.mlflow.log_artifact(str(checkpoint), ARTIFACTS)
            meta = {"classes": classes, "thresholds": thresholds}
            self.mlflow.log_dict(meta, f"{ARTIFACTS}/{META}")
        if not self.client.search_registered_models(filter_string=f"name = '{name}'"):
            self.client.create_registered_model(name)
        version = self.client.create_model_version(
            name, source=f"runs:/{run.info.run_id}/{ARTIFACTS}", run_id=run.info.run_id
        )
        return Version(name=name, version=str(version.version), run_id=run.info.run_id)

    def log_trials(self, project_id: int, trials: list[dict]) -> None:
        with self.mlflow.start_run(run_name=f"tune-{model_name(project_id)}"):
            self.mlflow.log_dict({"trials": trials}, "trials.json")
            for step, trial in enumerate(trials):
                if trial.get("score") is not None:
                    self.mlflow.log_metric("valid_map50_95", trial["score"], step=step)

    def champion(self, project_id: int) -> Version | None:
        from mlflow.exceptions import MlflowException

        name = model_name(project_id)
        try:
            found = self.client.get_model_version_by_alias(name, CHAMPION)
        except MlflowException as error:
            if error.error_code in ("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"):
                return None
            raise
        return Version(name=name, version=str(found.version), run_id=found.run_id)

    def promote(self, project_id: int, version: str) -> None:
        self.client.set_registered_model_alias(model_name(project_id), CHAMPION, version)

    def fetch(self, version: Version, into: Path) -> Fetched:
        """Downloaded once."""
        folder = into / version.name / version.version / ARTIFACTS
        if not (folder / META).exists():
            folder.parent.mkdir(parents=True, exist_ok=True)
            self.mlflow.artifacts.download_artifacts(
                run_id=version.run_id, artifact_path=ARTIFACTS, dst_path=str(folder.parent)
            )
        meta = json.loads((folder / META).read_text())
        return Fetched(checkpoint=next(folder.glob("*.pth")), **meta)

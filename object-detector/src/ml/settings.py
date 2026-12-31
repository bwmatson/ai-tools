"""The worker's settings: it runs on this machine, outside Docker."""

from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.models import Embedder, Finder, Matcher, Proposer

PACKAGE = Path(__file__).resolve().parents[2]  # object-detector/
# Always blocked, whatever .env says.
BUILTIN_EXCLUDED = ("wsl", "wslg")


class MlSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PACKAGE.parent / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    api_url: str = Field("http://127.0.0.1:7730", validation_alias="OBJECT_DETECTOR_API_URL")
    images_root: Path = Field(Path("/mnt"), validation_alias="OBJECT_DETECTOR_IMAGES_DIR")
    excluded_folders: str = Field("", validation_alias="OBJECT_DETECTOR_EXCLUDED_FOLDERS")
    data_dir: Path = Field(PACKAGE / "data", validation_alias="OBJECT_DETECTOR_DATA_DIR")
    managed_services_host: str = "localhost"
    mlflow_uri: str = Field(
        "", validation_alias=AliasChoices("OBJECT_DETECTOR_MLFLOW_URI", "MLFLOW_TRACKING_URI")
    )
    # shared-infra's LLM gateway, and this service's own virtual key on it.
    gateway_url: str = Field(
        "http://localhost:7001/v1", validation_alias="OBJECT_DETECTOR_LITELLM_URL"
    )
    gateway_key: SecretStr = Field(SecretStr(""), validation_alias="OBJECT_DETECTOR_LITELLM_KEY")
    claude_model: str = Field("", validation_alias="OBJECT_DETECTOR_CLAUDE_MODEL")

    # Which pretrained model does each job (src/ml/vision).
    finder: Finder = Field(Finder.SAM3, validation_alias="OBJECT_DETECTOR_FINDER")
    embedder: Embedder = Field(Embedder.DINOV3, validation_alias="OBJECT_DETECTOR_EMBEDDER")
    matcher: Matcher = Field(Matcher.SIGLIP2, validation_alias="OBJECT_DETECTOR_MATCHER")
    proposer: Proposer = Field(Proposer.OWLV2, validation_alias="OBJECT_DETECTOR_PROPOSER")

    # For a class the photo's labels name, a match this share of the usual confidence
    # is suggested when nothing better is found. 1 looks no harder than usual.
    clue_share: float = Field(1, gt=0, le=1, validation_alias="OBJECT_DETECTOR_CLUE_SHARE")

    # shared-infra's gpu-broker, which grants the GPU's memory.
    broker_url: str = Field("http://127.0.0.1:7040", validation_alias="GPU_BROKER_URL")
    broker_key: SecretStr = Field(SecretStr(""), validation_alias="GPU_BROKER_API_KEY")
    # How long a job that found the GPU busy waits before trying again.
    retry_seconds: int = Field(300, ge=1, validation_alias="OBJECT_DETECTOR_RETRY_SECONDS")
    train_free_mib: int = Field(10000, validation_alias="OBJECT_DETECTOR_TRAIN_FREE_MIB")
    infer_free_mib: int = Field(3500, validation_alias="OBJECT_DETECTOR_INFER_FREE_MIB")

    @property
    def excluded(self) -> tuple[str, ...]:
        named = (name.strip().strip("/") for name in self.excluded_folders.split(","))
        return tuple(dict.fromkeys([*filter(None, named), *BUILTIN_EXCLUDED]))

    @property
    def tracking_uri(self) -> str:
        return self.mlflow_uri or f"http://{self.managed_services_host}:5000"

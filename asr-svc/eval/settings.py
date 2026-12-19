from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """The tool's environment: `ASR_EVAL_URL`, `ASR_EVAL_API_KEY`, `HF_TOKEN`,
    `ASR_EVAL_RESULTS_DIR`. Nothing is read from a file."""

    model_config = SettingsConfigDict(env_prefix="ASR_EVAL_", frozen=True)

    url: str = "http://localhost:7700"
    api_key: str | None = Field(default=None, repr=False)
    hf_token: str | None = Field(default=None, validation_alias="HF_TOKEN", repr=False)
    # Beside the code, whatever the working directory: that is the git-ignored folder.
    results_dir: Path = Path(__file__).resolve().parent / "results"

    @field_validator("url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return value

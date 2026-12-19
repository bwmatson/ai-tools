"""Centralized env-driven config, via pydantic-settings. Field names map to
env vars case-insensitively, so `asr_start_timeout_s` reads
`ASR_START_TIMEOUT_S`. Nothing else in this package reads the environment."""

from typing import Annotated

from pydantic import StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict

# A commit hash, never a branch or tag name: a pinned model must not move.
Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Same port inside and out (host block: PORTS.md).
    port: int = 7700

    asr_model_id: str = "nvidia/nemotron-speech-streaming-en-0.6b"
    asr_model_revision: Revision
    asr_diarizer_model_id: str = "nvidia/Nemotron-3-Diarization"
    asr_diarizer_revision: Revision

    asr_start_timeout_s: float = 10
    asr_idle_timeout_s: float = 15
    # 0 turns the speech-idle timer off.
    asr_speech_idle_timeout_s: float = 60
    asr_max_session_s: float = 3600
    asr_ping_interval_s: float = 20
    asr_max_live_sessions: int = 2
    asr_max_speakers: int = 8
    # Seconds the models stay on the GPU after the last session or file job
    # ends; they then move to host memory until the next one. 0 keeps them on
    # the GPU for good.
    asr_gpu_idle_unload_s: float = 600
    # The file route: the PCM chunk fed to the models, and the longest file taken.
    asr_file_chunk_ms: int = 1120
    asr_max_file_s: float = 3600

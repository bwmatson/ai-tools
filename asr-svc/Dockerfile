# CUDA runtime base: the torch wheel `uv sync` resolves carries its own CUDA
# libraries, so the base only provides the driver-facing layer.
FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04

# git: uv fetches the `shared` package, a pinned git dependency (root
# pyproject.toml's `[tool.uv.sources]`).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON=3.12

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY asr-svc/pyproject.toml asr-svc/
# Another workspace member: uv reads every member's manifest.
COPY object-detector/pyproject.toml object-detector/
# ai-tools' own wire models (ai-tools-shared).
COPY shared/ shared/
RUN uv sync --frozen --no-dev --no-install-project --package asr-svc

COPY asr-svc/src/ asr-svc/src/
RUN uv sync --frozen --no-dev --package asr-svc
WORKDIR /app/asr-svc

ENTRYPOINT ["uv", "run", "--frozen", "asr-svc"]

# CUDA runtime base: the torch wheel `uv sync` resolves carries its own CUDA
# libraries, so the base only provides the driver-facing layer.
FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04

# git + openssh-client: uv fetches shared-infra's `shared` package, a pinned git
# dependency over SSH (root pyproject.toml's `[tool.uv.sources]`). The
# `github-shared-infra` host alias matches what local dev and CI use for the same
# URL; the key itself comes from the forwarded SSH agent (--mount=type=ssh below,
# docker-compose.yml's `ssh: [default]`), never baked into the image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates git openssh-client \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p -m 0700 /root/.ssh \
    && ssh-keyscan github.com >> /root/.ssh/known_hosts \
    && printf 'Host github-shared-infra\n    HostName github.com\n    User git\n' >> /root/.ssh/config

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON=3.12

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY asr-svc/pyproject.toml asr-svc/
# Another workspace member: uv reads every member's manifest.
COPY object-detector/pyproject.toml object-detector/
# ai-tools' own wire models (ai-tools-shared).
COPY shared/ shared/
RUN --mount=type=ssh uv sync --frozen --no-dev --no-install-project --package asr-svc

COPY asr-svc/src/ asr-svc/src/
RUN --mount=type=ssh uv sync --frozen --no-dev --package asr-svc
WORKDIR /app/asr-svc

ENTRYPOINT ["uv", "run", "--frozen", "asr-svc"]

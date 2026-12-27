# Build context: the repo root (see docker-compose.yml).
FROM node:22-alpine AS web
WORKDIR /app
COPY package.json package-lock.json ./
COPY packages/photo-core/package.json packages/photo-core/
COPY photo-studio/web/package.json photo-studio/web/
COPY object-detector/web/package.json object-detector/web/
RUN npm ci --workspace=object-detector-web
COPY object-detector/web/ object-detector/web/
RUN npm run build --workspace=object-detector-web

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python3
WORKDIR /app
# uv reads every workspace member's manifest, though only this one is installed.
COPY pyproject.toml uv.lock ./
COPY shared/pyproject.toml shared/
COPY asr-svc/pyproject.toml asr-svc/
COPY object-detector/pyproject.toml object-detector/
RUN uv sync --frozen --no-dev --no-install-project --package object-detector
COPY object-detector/src/ object-detector/src/
RUN uv sync --frozen --no-dev --package object-detector
COPY --from=web /app/object-detector/web/dist /app/web
USER 1000:1000
EXPOSE 7730
ENTRYPOINT ["/app/.venv/bin/object-detector"]

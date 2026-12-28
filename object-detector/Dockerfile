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
# git: uv fetches the `shared` package, a pinned git dependency (root
# pyproject.toml's `[tool.uv.sources]`).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python3
WORKDIR /app
# uv reads every workspace member's manifest, though only this one is installed.
COPY pyproject.toml uv.lock ./
COPY shared/pyproject.toml shared/
COPY asr-svc/pyproject.toml asr-svc/
COPY object-detector/pyproject.toml object-detector/
RUN uv sync --frozen --no-dev --no-install-project --package object-detector
# The box-tightening model: SAM 2.1 tiny (Apache-2.0), pinned by revision and hash.
# The folder first: --chmod would otherwise make it unreadable to the app.
RUN mkdir -p /app/sam
ADD --chmod=644 --checksum=sha256:4f30aacd3aaefbca81a0b7fe4c1fc96345570ea0a6f80ced599493d1b3be2e8c \
    https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/b9034919d2d898944252ac8984061e0efa48ed21/onnx/vision_encoder.onnx \
    /app/sam/vision_encoder.onnx
ADD --chmod=644 --checksum=sha256:e83df9866a5afe68ea7f0f721f18f65137fc3acbf0da1c74e946d363e09c69cc \
    https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/b9034919d2d898944252ac8984061e0efa48ed21/onnx/vision_encoder.onnx_data \
    /app/sam/vision_encoder.onnx_data
ADD --chmod=644 --checksum=sha256:874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf \
    https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/b9034919d2d898944252ac8984061e0efa48ed21/onnx/prompt_encoder_mask_decoder.onnx \
    /app/sam/prompt_encoder_mask_decoder.onnx
ADD --chmod=644 --checksum=sha256:e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47 \
    https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/b9034919d2d898944252ac8984061e0efa48ed21/onnx/prompt_encoder_mask_decoder.onnx_data \
    /app/sam/prompt_encoder_mask_decoder.onnx_data
COPY object-detector/src/ object-detector/src/
RUN uv sync --frozen --no-dev --package object-detector
COPY --from=web /app/object-detector/web/dist /app/web
USER 1000:1000
EXPOSE 7730
ENTRYPOINT ["/app/.venv/bin/object-detector"]

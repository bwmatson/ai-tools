# Where AIDE's scripts run (src/ml/tune/sandbox.py). Built by the worker on first
# use. Same versions as the host's `ml` extra, so results carry over.
# gcc: triton, under torch, compiles a helper for the GPU driver when training.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.16.0 torchvision "rfdetr[train]==1.14.1"
COPY harness.py /usr/local/lib/python3.12/site-packages/harness.py
ENV HF_HUB_OFFLINE=1 HOME=/tmp MPLCONFIGDIR=/tmp/matplotlib PYTHONDONTWRITEBYTECODE=1
WORKDIR /tmp

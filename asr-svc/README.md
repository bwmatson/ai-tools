# asr-svc — streaming speech-to-text with speaker labels

Two Transformers-hosted models on the GPU (an ASR model and a diarizer), behind
one FastAPI process: a WebSocket that streams partial and final transcripts with
speaker labels, and an OpenAI-compatible file route. Always containerized
(`asr-svc/Dockerfile`: CUDA base, `ffmpeg`, `uv sync --frozen --package asr-svc`);
`pyproject.toml`'s console script `asr-svc` (`src/main.py`'s `main`) starts it.
Reached as `http://asr-svc:7700` on the `shared-infra` network (the compose file attaches it there), or host port 7700
(dev 7434).

## HTTP API

| Route | Auth | Purpose |
|---|---|---|
| `GET /health` | open | `{"ready": bool}`; 503 until both models are loaded |
| `GET /v1/models` | `X-Api-Key` | the two models and their pinned revisions |
| `POST /v1/audio/transcriptions` | `X-Api-Key` | OpenAI-compatible file transcription, with speaker-labelled segments; 429 when no session slot is free |
| `WS /v1/stream` | `X-Api-Key` | client sends `start`, then PCM audio; server sends `partial`, `final`, `done`, `closing` events (`ai_tools_shared.models.asr`) |

## Settings

Env vars, read once by `src/settings.py`: `API_KEY` (the gate, via `shared.auth`),
`PORT` (7700), `ASR_MODEL_ID` / `ASR_MODEL_REVISION` and `ASR_DIARIZER_MODEL_ID` /
`ASR_DIARIZER_REVISION` (revisions are required commit hashes), the session
limits and timeouts (`ASR_START_TIMEOUT_S`, `ASR_IDLE_TIMEOUT_S`,
`ASR_SPEECH_IDLE_TIMEOUT_S`, `ASR_MAX_SESSION_S`, `ASR_PING_INTERVAL_S`,
`ASR_MAX_LIVE_SESSIONS`, `ASR_MAX_SPEAKERS`) and the file route's
`ASR_FILE_CHUNK_MS` / `ASR_MAX_FILE_S`, and `ASR_GPU_IDLE_UNLOAD_S` (below). Compose takes the key and revisions from
`ASR_API_KEY`, `ASR_MODEL_REVISION` and `ASR_DIARIZER_REVISION` in `.env`.

## GPU residency

The service does not hold GPU memory while idle. Both models load into host
memory at start; a live session (from its `start` message to its close) or a file
job holds a lease on the GPU. The first lease moves both models to CUDA, and
`ASR_GPU_IDLE_UNLOAD_S` seconds (default 600) after the last lease ends they move
back and the allocator's cache is released; a new lease before then cancels the
move. `0` loads straight onto the GPU and never unloads (the old behaviour); with
no GPU nothing moves. The first request after an idle spell pays the host-to-GPU
copy, which counts against `ASR_START_TIMEOUT_S`. If the move fails (for example
the GPU is full), the models go back to host memory and that request runs on the
CPU; the next request tries the GPU again. The CUDA context itself (about
0.3-0.5 GB) cannot be released without exiting the process, and compose's GPU
reservation stays, since it grants access, not memory. Logic: `src/backends/residency.py`.

## Outbound calls

Only the Hugging Face hub, and only on the first start: each pinned revision is
pulled into `HF_HUB_CACHE` (the machine's shared Hugging Face cache, `HF_CACHE_DIR`,
live; the dev stack's own `hf-hub-cache` volume), unless it is already there, after
which the process sets
`HF_HUB_OFFLINE` and never asks the hub again. Traces go to tempo over OTLP/HTTP.

## Evaluation

[eval/](eval/README.md) is a separate command-line tool (the `eval` extra, never in the image)
that measures a running service against pinned public datasets and writes a report. It changes
nothing here and runs outside CI.

## Core flow

Start-up loads both models in the background (`/health` reports not ready until
done). A session takes a slot (`ASR_MAX_LIVE_SESSIONS`), opens a stream on each
backend, feeds the decoded PCM to both, and the merger (`src/merge/`) labels each
ASR final with the speaker active over its window, relabelling earlier finals as
the diarizer revises. Timers end idle or over-long sessions; shutdown sends
`closing` with the reason `going_away` to every open session. The file route
decodes the upload with `ffmpeg`, runs the same models chunk by chunk and merges
the result into labelled segments.

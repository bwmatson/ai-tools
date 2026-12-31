# ai-tools

Standalone AI tools, each its own container(s): **asr-svc** (streaming
speech-to-text with speaker labels, on the GPU), **photo-studio** (a web app
for filling photo templates, and its API) and **object-detector** (a web app
for labelling photos with boxes). It was split
out of [~/shared-infra](../shared-infra/) — the platform repo — because it is a
tool for consumers of the platform, not part of the platform itself; see "Dependencies
on shared-infra" below. Nothing consumes it yet.

```bash
~/shared-infra/scripts/startup.sh   # first: creates the shared-infra network
./scripts/startup.sh                # then: `docker compose up -d`
./scripts/deploy.sh [asr-svc]       # rebuild + restart
uv run poe photo-studio             # develop photo-studio: API + web app, no Docker
./scripts/dev-stack.sh up|test|down [--purge]|status   # disposable second copy
```

Python services are a `uv` workspace (root [pyproject.toml](pyproject.toml)
lists members); the web app is an `npm` workspace (root [package.json](package.json)); config via `.env` (see [.env.example](.env.example)).

## Host ports: 7700–7799

This project owns host ports 7700–7799 and publishes nothing outside that block;
its dev stack has its own, 7800–7899, at the same offset (live 77NN is dev 78NN).
The machine-wide registry (every project's block) is
[~/shared-infra/PORTS.md](../shared-infra/PORTS.md) — update it in the same
change as any `ports:` edit here. 7680 (Windows Delivery Optimization) sits just
below the block: don't widen it downwards.

| Host port | What |
|---|---|
| 7700 | asr-svc (same port inside the container) |
| 7710 | photo-studio-web (nginx; same port inside) |
| 7720 | photo-booth's Metro dev server (`poe photo-booth`; not a container, dev only) |
| 127.0.0.1:7730 | object-detector (same port inside) |

Dev stack (project `ai-tools-dev`, `scripts/dev-stack.sh`; its override file's
header says what differs from the live stack):

| Host port | What |
|---|---|
| 7800 | asr-svc (container port 7700) |
| 7810 | photo-studio-web (container port 7710) |
| 127.0.0.1:7830 | object-detector (container port 7730) |

[tests/test_dev_stack_config.py](tests/test_dev_stack_config.py) checks the
merged config can't collide with the live stack.

## Services

| Service | Host port | Purpose |
|---|---|---|
| [asr-svc](asr-svc/) | 7700 | Streaming speech-to-text with speaker labels on the GPU: a WebSocket stream route and an OpenAI-compatible `/v1/audio/transcriptions` file route, over two Transformers-hosted models pulled from the Hugging Face hub on first start. Gated by `X-Api-Key`. Its `eval/` tool (the `eval` extra, [README](asr-svc/eval/README.md)) measures a running instance against pinned public datasets, outside CI. Read its README before changing it. |
| [photo-studio](photo-studio/) | 7710 | Drag photos into a design template, zoom and pan each inside its frame (never past its bounds), export a PNG. A static React + TypeScript app (`web/`, an npm workspace, root `package.json`) served by nginx: frame detection runs in the browser, so there is no backend. Read its README. |
| [photo-booth](photo-booth/) | 7720 (Metro, dev only) | Android photo-booth app (React Native, Expo SDK 58) for the Magic Mirror booth and a Galaxy S24: a template, a camera session per guest, review and email. Standalone on the device: its only network use is SMTP. Its own npm project and lockfile (not a workspace: Expo pins its own React). APKs build in Docker (`poe photo-booth-apk`), installed from Google Drive. Read its README. |
| [object-detector](object-detector/) | 7730 (this machine only) | Labelling photos with boxes: React app and FastAPI backend in one container, no login. Boxes are in Postgres on pi-server; photos are read from `OBJECT_DETECTOR_IMAGES_DIR`, read-only. Read its README. |
| [packages/photo-core](packages/photo-core/) | — | Pure TypeScript (no DOM, no React Native) shared by photo-studio and photo-booth: frame geometry and placement, frame detection, the email outbox's rules. Shipped as source; each app's bundler compiles it. Change behaviour here, not in an app. |
| [shared](shared/) | — | **ai-tools-shared** (module `ai_tools_shared`): this repo's own wire models (`models/asr.py`), imported by the owning service and any client. |

Design record and known limits: [docs/asr-local-design.md](docs/asr-local-design.md)
(written while asr-svc was a shared-infra member — its port and `shared-infra`
references are historical), [docs/asr-known-limits.md](docs/asr-known-limits.md).

## Dependencies on shared-infra

| ai-tools consumer | shared-infra / managed service | How it's reached |
|---|---|---|
| asr-svc | the external `shared-infra` network (alias `asr-svc`, so `http://asr-svc:7700` for a future consumer such as litellm) | compose attaches to it; created by shared-infra's `startup.sh` (the dev stack's counterpart is `shared-infra-dev`) |
| asr-svc | tempo (managed, pi-server; OTLP traces) | `http://$MANAGED_SERVICES_HOST:4318` — spans sent while the Pi is down are lost, never block a request |
| asr-svc | the machine's one Hugging Face cache | `HF_CACHE_DIR` in `.env`, the same directory shared-infra's `llm-local`/`llm-embeddings` mount; keep the two `.env` values equal |
| object-detector's worker | shared-infra's gpu-broker (GPU memory leases; `GPU_BROKER_API_KEY`) | `http://127.0.0.1:7040` |
| object-detector | Postgres (managed, pi-server; databases `objectdetector`, `objectdetector_dev`, role `objectdetector`) | `${DB_HOST:-$MANAGED_SERVICES_HOST}:${DB_PORT:-5432}`; `scripts/db-bootstrap.sh` (run by `startup.sh`) creates them |
| every container's logs | promtail (shared-infra, host-wide) → the managed Loki | nothing to configure — it discovers containers host-wide, so `loki-log-correlation` works here too |

Secrets in both `.env` files that must agree: `POSTGRES_PASSWORD`. (asr-svc has
no consumer; `ASR_API_KEY` is only this repo's.) Settings shared with shared-infra's
`.env`: `MANAGED_SERVICES_HOST`, `HF_CACHE_DIR`.

`shared` (`shared.auth`, `shared.logging_config`, `shared.otel`) is not part of
shared-infra: it comes from the public
[shared-packages](https://github.com/bwmatson/shared-packages) repo, a git
dependency pinned to a commit in the root `pyproject.toml`, fetched over HTTPS
by `uv sync`, Docker builds and CI with no key. Bump the SHA and `uv lock` to
pick up a change. `shared-testing` (test
helpers, including the root `conftest.py`'s guard) and `shared-ops` come from the
same commit; `scripts/boot-mounts.sh` is shared-ops' script, committed here — change
it there and refresh it with `uv run python -m shared_ops sync scripts boot-mounts.sh`.

## Conventions

The same as ~/hermes' and ~/shared-infra's:

- **Env config** through `pydantic-settings` (`asr-svc/src/settings.py`), not
  `os.environ` in new code.
- **Types are pydantic models**, not dataclasses; closed sets of strings are
  `StrEnum`s.
- **Tool config in `pyproject.toml`** (`[tool.ruff]`, `[tool.pytest.ini_options]`,
  `[tool.poe]`); yamllint's is `.yamllint`.
- **Wire models** live in [shared/ai_tools_shared/models/](shared/ai_tools_shared/models/),
  imported by both the service and every client; generic utilities come from
  the `shared` package (below), never copied here.
- **Auth** is a single `X-Api-Key` header checked through `shared.auth` (asr-svc).
  photo-studio has none: it is a local tool on the LAN, and a browser app can't
  hold a secret anyway. Don't expose 7710 beyond it.
- **Web app stack** follows ~/hermes' agui-frontend (React 19, Vite, Tailwind 4,
  TypeScript, oxlint) plus Vitest for its pure logic and jsdom screen tests,
  with functions held to a complexity of 10 (oxlint's cyclomatic `complexity`;
  complexipy's cognitive complexity for Python); `vite` is a patched release,
  since 8.2.x (the version hermes pins) has a critical advisory.
- **Keeping READMEs current**: a change to a service's endpoints, outbound calls
  or core flow updates its README in the same change, and a new edge to
  shared-infra updates the table above.
- **Test tiers**: unmarked tests run anywhere (`pytest`, CI). `e2e` tests need
  the live service and the real models — excluded by default, run with
  `pytest -m e2e` (`scripts/dev-stack.sh test` runs them against the dev stack).
  asr-svc's `eval/` tests are separate again (`poe eval-test`).
- **Test layout**: a member's `tests/` mirrors its source folders; marked tests
  go under `tests/integration/` with a `_live_stack` suffix when split out. No
  `__init__.py`, so test basenames are unique per member.
- **Running the whole suite**: `poe test`, one member at a time in its own
  environment (a bare rooted `pytest` is refused by `conftest.py`: members own a
  top-level `src` package). asr-svc's tests need `--extra cpu` outside the image
  (CPU torch; the image keeps CUDA) — `poe test` and CI do that.
- **Deploys**: `scripts/deploy.sh` (plain rebuild+restart) — no service here
  holds in-process job state that would need a blue/green deploy.
- **Git**: show diffs and wait for a go-ahead before committing.

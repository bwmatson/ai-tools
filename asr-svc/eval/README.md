# eval — measuring asr-svc against public datasets

A command-line tool that runs a running asr-svc over clips of pinned public datasets and writes a
report: word error rate (WER) and diarization error rate (DER), speaker counts, latency and a
comparison of the streaming and file routes. It **measures only**: it makes no decision about the
service and changes nothing in it. Nothing here runs in CI: the tool's own tests (`eval/tests/`)
use fakes and run only with `poe eval-test` from the repository root. `poe test`, a bare
`pytest asr-svc` and CI never collect them. One test, `tests/integration/test_quick_run_live_stack.py`,
is the exception: it runs a quick profile against a real service. Export `ASR_URL` (the dev
stack's `http://127.0.0.1:7434`) and `ASR_API_KEY` (the dev stack's asr-svc key, from the live
`.env`), then `poe eval-test -m e2e`; it needs the dev stack, the hub and about 24
minutes. `scripts/dev-stack.sh test` does not run it.

## Running it

The tool lives in the `eval` extra, which the service and its image never install. From `asr-svc/`:

```bash
uv run --extra eval --extra cpu python -m eval check                     # the service's models
uv run --extra eval --extra cpu python -m eval run --dry-run             # the plan, nothing fetched
uv run --extra eval --extra cpu python -m eval run --profile quick       # the default profile
uv run --extra eval --extra cpu python -m eval limits --run eval/results/<run-id> [--write]
```

`run` options: `--config` (default `eval/config.toml`), `--profile`, `--dry-run`, `--yes`,
`--pace` (above 0; a pace other than 1 marks latency "not comparable"), `--skip-inaccessible`,
`--include-unverified`.

`limits` options: `--run` (a run directory, required), `--write` (update the document instead of
printing), `--document` (default `docs/asr-known-limits.md` at the repository root).

The access check (hub metadata only, no audio) runs before the plan is printed, so with the
committed config, where CallHome is gated, even `run --dry-run` needs `HF_TOKEN` or
`--skip-inaccessible`.

## Environment variables

| Variable | Meaning |
|---|---|
| `ASR_EVAL_URL` | The service, default `http://localhost:7700` |
| `ASR_EVAL_API_KEY` | The service's `X-Api-Key` |
| `HF_TOKEN` | Hugging Face token, needed for gated sets |
| `ASR_EVAL_RESULTS_DIR` | Where results go, default `eval/results/` (git-ignored) |

## Datasets

`config.toml` pins each set by hub id and 40-hex commit revision; `DATASETS.md` records each one's
licence, attribution and the date its card was read. Clips are chosen deterministically from the
pins, so the same pins give the same clips.

A gated set (CallHome today) needs its terms accepted once per account: open the dataset page
while logged in, accept the terms, create a read token and set `HF_TOKEN`. Before downloading,
`run` checks the token can read every selected set; if not it exits 4 naming the set and the card
URL, or with `--skip-inaccessible` runs the rest and lists the skipped sets in the report. A set
whose `verified` flag is false is skipped unless `--include-unverified` is given.

## Profiles and budget

- `quick` (default): 3 clips per set, each up to 120 s: at most 24 minutes of audio, so about 24
  minutes at pace 1.0.
- `full`: 20 clips per set, each up to 600 s. Over 60 minutes of audio, so it needs `--yes`.

`run` prints the plan (clips, audio minutes, estimated wall clock) first; `--dry-run` stops there.

## Exit codes

0 ok; 2 configuration (settings, config file, profile, `--pace`, a plan over 60 minutes without
`--yes`); 3 service (unreachable, key rejected, models loading); 4 dataset (not readable).

## Results and the known-limits document

Each run writes `report.json` and `summary.md` under `<results dir>/<run-id>/`. `limits` merges a
report into `docs/asr-known-limits.md`: it prints the result, or with `--write` updates the
document in place: the Streaming, File route and Run cells of a known condition are refreshed, a
new condition is added as `undecided`, and Status and Notes of a known row and any row the report
does not mention are left as they were. Deciding a status is for a person.

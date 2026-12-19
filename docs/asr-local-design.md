# Local streaming ASR with speaker labels — design

> **Moved.** asr-svc now lives in ~/ai-tools (host port 7700, dev 7800), no longer a shared-infra member. This design record was written while it was one; its port numbers, `PORTS.md` links and `shared-infra` workspace references are as of then.

Status: **draft for review** · Written 2026-10-13 · Owner: shared-infra

A design for running **natively streaming** automatic speech recognition (ASR)
locally, with weights pulled from Hugging Face: live audio in, text out as it
is spoken, **labelled by speaker** (diarization is required, [§7](#7-diarization-required)).
Audio files go through the same streaming path. The candidates are
compared on accuracy, latency, size and GPU memory using **external evidence
only** (model cards, papers). We are not running local benchmarks to choose.

Models that are not natively streaming — Whisper, offline Parakeet, and
offline LLM-style ASR — are out of scope. [§8](#8-alternative-considered-simulated-streaming)
records why, with the numbers.

Every figure carries a bracketed source `[n]` listed in
[Sources](#11-sources), with its evidence tier:

| Tier | Meaning |
|---|---|
| **T1** | The model's own Hugging Face card, a paper, or the runtime's own docs |
| **T2** | Third-party blog, aggregator or mirror |
| **EST** | Our own arithmetic; the formula is shown |

Anything not cited is a design choice, not a fact. Cards are written by the
model's authors, so a T1 figure is a vendor claim until independently
reproduced.

---

## Decision summary

| Decision | Choice | Details |
|---|---|---|
| **ASR model** | [`nvidia/nemotron-speech-streaming-en-0.6b`](https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b) | [§4](#result) |
| **Diarizer** | [`nvidia/Nemotron-3-Diarization`](https://huggingface.co/nvidia/Nemotron-3-Diarization) | [§7.7](#77-result) |
| **Runtime** | Hugging Face Transformers `>=5.18.0,<6` for both models | [§5.4](#54-runtime-decision-and-packages) |
| **How they combine** | Path A: ASR and diarizer run side by side on the same PCM; the shell merges speaker labels into the text by time | [§7.2](#72-how-it-fits-into-a-streaming-service) |
| **Default settings** (design choices) | Live: ASR 0.56 s (`set_num_lookahead_tokens(6)`), diarizer `low_latency` (1.04 s). Files: ASR 1.12 s, diarizer run offline over the whole file | [§6](#6-service-design) |
| **Service** | `asr-svc`, a new shared-infra workspace member: WebSocket `/v1/stream` and OpenAI-compatible `/v1/audio/transcriptions` | [§5](#5-hosting-architecture), [§6](#6-service-design) |

**Fallbacks, if evidence changes:** NeMo as the runtime for the same models;
`nvidia/nemotron-3.5-asr-streaming-0.6b` for the ASR (multilingual,
OpenMDW-1.1); the integrated multitalker path (path B) if chunk-level timing
proves too coarse; Voxtral Realtime if accuracy outweighs the 16 GB it needs.

The build is specified as the abk change `asr-streaming-service` in the
planning repo (`~/shared-meta-agent/openspec/changes/asr-streaming-service/`).

---

## 1. Goals, non-goals, requirements

**Goals**

- Transcribe **live audio** with partial text while the speaker is still
  talking, and **audio files** by feeding them through the same stream faster
  than real time. File accuracy is then the *streaming* accuracy at the chosen
  delay, so file jobs use the model's highest-delay setting ([§6](#6-service-design)).
- Label every piece of text with **who said it** (speaker diarization), live
  and for files ([§7](#7-diarization-required)).
- Weights come from Hugging Face, pinned by revision.
- Run on this machine's GPU if memory allows; the same service runs on Modal
  if it doesn't ([§3.4](#34-local-vs-modal)).
- Reusable hosting: the serving shell is not welded to one model or runtime.

**Requirements**

| Requirement | Value | Why |
|---|---|---|
| Streaming | **Native**: the model itself emits text incrementally from a continuous audio stream | Each audio frame is processed once; no re-transcription of a buffer ([§8](#8-alternative-considered-simulated-streaming)). The NVIDIA cards state this for their cache-aware design [1][2]; the Kyutai and Voxtral cards describe delayed-streams decoding without making that claim. |
| English | **Sufficient** | A smaller or better English-only model is preferred; multilingual models are compared. |
| Speed | **RTFx ≥ 20 for the whole pipeline** (ASR + diarizer), single stream, where figures are published | Project guidance, applied to the pipeline because the models share one GPU and their loads add: `1/R = 1/R_asr + 1/R_diar`. The diarizer therefore raises the bar for the ASR to roughly 23–42× ([§7.6](#76-speed-budget-for-the-whole-pipeline)). A native streamer only has to beat real time on each stream, so 20 leaves room for concurrent streams ([§3.5](#35-concurrency)). |
| Latency | Text within about a second of speech; lower is better; speaker labels may arrive up to ~1–2 s later | Voice input, dictation. Diarizers add their own buffer ([§7](#7-diarization-required)). |
| **Diarization** | **Required**, live and file. Speaker count to confirm: up to 4 is the working assumption, 8 preferred | Meetings and calls are unusable without it. Chosen on the metrics in [§7.3](#73-metrics-for-choosing-a-model). |
| Evidence | External only | No local benchmark phase. |

**Non-goals (v1)**: speaker *identification* (naming people), translation,
text-to-speech, wake-word detection, fine-tuning.

**Possible consumers** (open questions, not requirements): native Hermes voice
input, agui-frontend microphone input, ingestion of audio files.

## 2. Constraints

- **One shared GPU.** An RTX 3090 with 24 GB (`nvidia-smi` on this host;
  ~2.3 GB in use at idle). Ollama on the same GPU is the dominant consumer:
  the `local` alias runs a 10 GB Q8 9B model with `OLLAMA_CONTEXT_LENGTH` set
  to 131072, the embedding alias runs a 4.7 GB model, and a 17 GB 27B model is
  also installed (`ollama list`;
  `/etc/systemd/system/ollama.service.d/override.conf`). Ollama loads and
  unloads on demand, so the ASR service competes with whatever is resident.
  The long context makes the KV cache large on top of the weights, so the
  budget is deliberately conservative.
- **WSL2.** Microphone capture happens in the client (browser or host
  process), never in a container. The service only receives PCM over a
  WebSocket, or a file over HTTP.
- **Platform conventions** (`CLAUDE.md`): pydantic-settings for env config,
  `X-Api-Key` auth via `shared.auth`, wire models in
  `shared/shared/models/<service>.py`, OTel to Tempo, host ports only inside
  7000–7099 and registered in [PORTS.md](../PORTS.md), and adding a service to
  the `shared-infra` network is a public-interface change.
- **Precedent for model hosting**: hermes' `llm/` runs llama.cpp locally or on
  Modal from one image, behind litellm's `modal` alias. litellm is the single
  LLM egress point; it can proxy an OpenAI-style `/audio/transcriptions`
  route, which is not yet used here.

## 3. Candidates, from external evidence

### 3.1 Native-streaming models

Every model here is open-weight on Hugging Face and streams natively: a
cache-aware encoder (NVIDIA) or a delayed-streams decoder (Kyutai, Mistral).
"Delay" is how long a word is held back before it is emitted; in the NVIDIA
models it is the chunk size, in the others a fixed text lag.

| Model (HF repo) | Params | License | Languages | Delay / latency setting | English accuracy (WER, lower is better) |
|---|---|---|---|---|---|
| `nvidia/nemotron-speech-streaming-en-0.6b` | 600M [1] | NVIDIA Open Model License [1] | **English** [1] | 80 ms · 160 ms · 560 ms · 1.12 s, chosen at inference [1] | Open ASR average: **6.93** at 1.12 s · 7.07 at 0.56 s · 7.67 at 0.16 s · 8.43 at 0.08 s [1] |
| `nvidia/nemotron-3.5-asr-streaming-0.6b` | 600M [2] | OpenMDW-1.1 [2] | 40 locales, 32 transcribing out of the box, English included [2] | 80 · 160 · 320 · 560 ms · 1.12 s [2] | **FLEURS** English: 9.43 at 80 ms · 8.88 · 8.27 · 7.99 · **7.91** at 1.12 s [2] |
| `nvidia/parakeet_realtime_eou_120m-v1` | 120M [3] | NVIDIA Open Model License [3] | **English**, no punctuation or capitalisation [3] | 80–160 ms; end-of-utterance detected in 160 ms (median), 320 ms (95th percentile) [3] | Open ASR average **9.30** at 160 ms [3] |
| `kyutai/stt-1b-en_fr` | ~1B [5] | CC-BY-4.0 [5] | English, French [5] | **0.5 s** fixed [5]; includes a semantic voice-activity detector [5] | Not on the card [5] |
| `kyutai/stt-2.6b-en` | ~2.6B (Hub metadata 3B) [4] | CC-BY-4.0 [4] | **English** [4] | **2.5 s** fixed [4] | Open ASR mean **6.4** [4] |
| `mistralai/Voxtral-Mini-4B-Realtime-2602` | ~4B: 3.4B LLM + 970M encoder [6] | **Apache-2.0** [6] | 13 [6][7] | 80 ms–2.4 s, **default 480 ms** [6] | FLEURS multilingual average 8.72 at 480 ms, 6.73 at 2.4 s; long-form English ("Meanwhile") **5.05** at 480 ms; Open ASR mean 7.68 at an unstated delay [6] |
| `Qwen/Qwen3-ASR-0.6B`, `-1.7B` *(reference)* | 0.9B (Hub), ~2B [8][9] | Apache-2.0 [8][9] | 52 languages and dialects, **no English-only variant** [8][9] | Streaming only through vLLM [8][9] | 0.6B: LibriSpeech 2.54 / 6.27 streaming (2.11 / 4.55 offline). 1.7B: LibriSpeech 1.95 / 4.51 streaming [8][9] |

**Reading the table**

- **WER is only comparable within a benchmark *and* a delay.** The Open ASR
  average, FLEURS, LibriSpeech and long-form "Meanwhile" are different test
  sets. The Open ASR averages are the closest thing to a common yardstick, but
  they were taken at different delays: Nemotron-en 6.93 at 1.12 s [1],
  Kyutai-2.6B 6.4 at its fixed 2.5 s [4], Voxtral 7.68 at an unstated delay
  [6]. Read them as "same order of accuracy", not as a ranking. The FLEURS
  figures are **not** comparable across models: Nemotron 3.5's is English
  only [2], Voxtral's is a multilingual average [6].
- **Nemotron 3.5 vs the English model:** the cards give accuracy on different
  benchmarks, so we cannot say from the cards which is more accurate for
  English. They do say 3.5 is multilingual and the English model is
  English-only [1][2].
- **Latency is a dial, not a constant**, for Nemotron and Voxtral. More delay
  buys accuracy: Nemotron-en 8.43 → 6.93 from 80 ms to 1.12 s [1]; Voxtral
  FLEURS 8.72 → 6.73 from 480 ms to 2.4 s [6].
- **The Kyutai 2.6B** has the lowest Open ASR average on its card (6.4) but
  holds each word 2.5 s [4], which does not feel live; its 1B sibling has
  0.5 s but no published WER [5].
- **The EOU model** is a 120M turn-taking tool: weakest accuracy, no
  punctuation, but it signals "the speaker stopped" itself [3].
- **Qwen3-ASR** is a reference. Its streaming mode works only under vLLM, does
  not support batch inference or timestamps, and costs accuracy (0.6B:
  4.40 average streaming vs 3.48 offline) [8].

### 3.2 Speed

| Model | Published speed |
|---|---|
| Nemotron streaming (en) | None on the card [1] |
| Nemotron 3.5 | No RTFx. On one H100 at 80 ms it cites **240 concurrent streams vs 14** for Parakeet-RNNT-1.1B (~17×), and at 1.12 s **2,400 vs 400** (6×) [2] |
| Parakeet EOU 120M | None [3] |
| Kyutai 2.6B | RTFx **88.4** [4] |
| Kyutai 1B | None [5] |
| Voxtral Realtime | RTFx **93.3** (leaderboard widget) [6]; "throughput exceeding 12.5 tokens/second" for real-time [6] |

Where RTFx is published it clears the ≥ 20 guidance (88 and 93), but those are
leaderboard figures, not streaming on a shared 3090. **The primary
(Nemotron-en) has no published speed at all**, so the ≥ 20 guidance cannot be
confirmed for it from its card; the only evidence is the sibling Nemotron 3.5's
concurrency claim, which is more relevant to a live service than RTFx
([§3.5](#35-concurrency)) but is a different model's card and a vendor claim.
This gap is carried into the risks ([§9](#9-open-questions-and-risks)).

**The guidance applies to the pipeline, not to the ASR alone.** Because
diarization is required and shares the GPU, the budget is for ASR plus
diarizer together: with Nemotron-3-Diarization taking 0.6–2.6% of the GPU per
stream, the ASR must reach about 23–42× on its own
([§7.6](#76-speed-budget-for-the-whole-pipeline)). Kyutai's 88 and Voxtral's 93
are ASR-only (and leaderboard) figures; adding the diarizer gives a pipeline
speed of about 57× / 59× with a compiled diarizer and 26× / 27× with an eager
one, so both still clear 20 on paper (EST).

### 3.3 GPU memory

**No card states a VRAM requirement**, except Voxtral's: "≥ 16 GB" [6].
Nemotron's cards say only that maximum audio length depends on GPU memory
[1][2], and Qwen3-ASR advises capping vLLM's `gpu_memory_utilization` [8].
The rest are **estimates**.

Formula (EST): `weights = params × bytes per parameter` (bf16 = 2), then a
**+1–2 GB** allowance for the CUDA context and activations, plus per-stream
state (below). Treat results as ±50%.

| Model | Weights, bf16 (EST) | Working range, one stream (EST) | Notes |
|---|---|---|---|
| Parakeet EOU 120M | 0.24 GB | **<1 GB** | |
| Nemotron streaming (en) and 3.5 | 1.2 GB (a GGUF build exists for NeMo-Speech.cpp; the English card names q8_0 [1][2]) | **~2–3 GB** | Cache-aware: per-stream state is a small cache of earlier frames [1] |
| Kyutai 1B | 2 GB | **~3–4 GB** | |
| Qwen3-ASR-0.6B | 1.8 GB (0.9B per Hub [8]) | **~3–4 GB** | vLLM pre-allocates a GPU fraction unless capped [8] |
| Kyutai 2.6B | 5.2–6 GB (2.6B or 3B per Hub [4]) | **~7–8 GB** | Decoder-only transformer: attention state per stream |
| Qwen3-ASR-1.7B | ~4 GB | **~5–6 GB** | Same vLLM caveat |
| **Voxtral Realtime 4B** | 8–9 GB (4.37B × 2 bytes) | **≥ 16 GB (card [6])** | Card figure covers the vLLM server, whose default context is ~3 hours [6] |
| **Diarizer**: Nemotron-3-Diarization (99.2M [13]) | 0.2 GB | **~1 GB** | Required on top of the ASR model; one diarizer serves a session. Card gives no memory figure [13] |
| Diarizer: Sortformer v2.1 (117M [14]) | 0.23 GB | **~1 GB** | No memory figure on the card [14] |
| Integrated alternative: multitalker Parakeet (600M [16]) | 1.2 GB **per instance** | **~2–3 GB × speakers (EST)** | The card runs **one model instance per speaker** [16]; whether instances share weights is not stated |

**Per-stream state.** Each extra concurrent stream adds state: a small
encoder/decoder cache for the NVIDIA models, an LLM attention cache for Kyutai
and Voxtral (Voxtral's sliding-window attention bounds it [6][7]). No card
quantifies this.

### 3.4 Local vs Modal

**Available headroom on this GPU** = 24 GB − whatever Ollama has resident (EST: model sizes from `ollama list`, plus an allowance for the KV cache, which at 131k context is large and unmeasured here).

| Ollama state (this machine) | Approx. resident | Headroom for ASR |
|---|---|---|
| Idle, nothing loaded (now) | ~2.3 GB total used | ~21 GB |
| 9B Q8 chat model (10 GB) + KV cache at long context | 10 GB + KV | ~8–12 GB |
| Above + embedding model (4.7 GB) | ~15 GB + KV | ~4–8 GB |
| 27B Q4 model (17 GB) + embedding model | ~22 GB | **~0–2 GB — no fit** |

| Candidate | Idle GPU | Alongside the 9B chat + embedding models | With the 27B resident |
|---|---|---|---|
| Parakeet EOU, Nemotron (≤ ~3 GB) | Yes | **Yes** | Only if Ollama unloads something |
| Kyutai 1B, Qwen3-ASR-0.6B (~3–4 GB) | Yes | Yes | No |
| Kyutai 2.6B (~7–8 GB), Qwen3-ASR-1.7B (~5–6 GB) | Yes | Tight | **No** |
| **Voxtral Realtime (≥ 16 GB)** | Yes | **No** | **No** |

The diarizer adds about 1 GB (EST) to every row above. The integrated
multitalker option costs ~2–3 GB per active speaker (EST), so 4 speakers is
~8–12 GB. Memory alone does not force Modal for the 0.6B-class models; the constraint is
**contention** with Ollama. **Voxtral does need an exclusive GPU or Modal**: at
16 GB it only fits when Ollama has little loaded.

**What a Modal-hosted ASR would change:**

- Modal supports WebSockets on `@modal.web_server` / `@modal.asgi_app` (full
  RFC 6455; no `permessage-deflate`, messages ≤ 2 MiB, one connection per
  function call) [15], so the same streaming protocol can run there.
- A cold start with no warm container "might take a few seconds" [15]:
  noticeable at the start of a live session; a warm container trades that for
  idle GPU cost.
- Audio leaves the machine, which is more sensitive than the text already sent
  to Modal for `modal` alias requests. That is a policy decision.
- Cost shifts from "nothing marginal" to GPU-seconds, like the existing
  `modal` alias.
- The service shell runs unchanged in either place.

**Conclusion:** host locally with a 0.6B-class model. Revisit Modal if the
chosen model grows past ~6 GB, or if contention with the 27B model recurs.

### 3.5 Concurrency

A cache-aware streamer holds a small cache per stream, so one GPU serves many
streams. Nemotron 3.5's card reports **240 concurrent streams at 80 ms on one
H100** (2,400 at 1.12 s), against 14 (400) for Parakeet-RNNT-1.1B [2] — a
vendor claim on a datacenter GPU, so not transferable to a 3090 in absolute
terms. The planning fact is that for NVIDIA's models concurrency, not
single-stream speed, is the sizing question; one or two interactive sessions
are expected to be well inside the limit, though that is an inference, not a
measurement. A **max concurrent sessions**
setting protects the other tenants ([§6](#6-service-design)).

### 3.6 Timestamps and output format

Diarization is required, so **timing is no longer optional**: a separate
diarizer outputs "speaker X was active from t₁ to t₂", and the shell can only
attach that to text if it knows when the text was spoken ([§7.2](#72-how-it-fits-into-a-streaming-service)).

| Model | Timestamps | Punctuation / capitalisation |
|---|---|---|
| Nemotron streaming (en) | Not shown for local use; the hosted Riva example enables "word time offsets" [1] | Yes [1] |
| Nemotron 3.5 | Not mentioned [2] | Yes; in auto-detect mode appends a language tag [2] |
| Parakeet EOU | Not specified [3] | **No** [3] |
| Kyutai 1B and 2.6B | **Derivable at token level**: subtract the text stream's offset (0.5 s or 2.5 s) from the frame time [4][5] | 2.6B: yes [4]; 1B: not stated [5] |
| Voxtral Realtime | Not mentioned [6] | Not stated [6] |
| Qwen3-ASR | **Streaming cannot return timestamps** at all; only offline with a separate forced aligner [8] | — |
| Multitalker Parakeet (integrated) | Word timestamps not stated; output is speaker-tagged text written in SegLST format [16] | Not stated [16] |

Timestamps are weakly documented across the NVIDIA and Voxtral cards. Because
diarization is required, this is a **blocking risk for the primary ASR** unless
the shell can time the text itself: it knows exactly which audio chunk it fed
and when, so it can stamp emitted text at **chunk resolution** (80 ms – 1.12 s
for Nemotron), at the cost of misattributing words at speaker changes inside a
chunk ([§7.2](#72-how-it-fits-into-a-streaming-service)). Kyutai's derivable
token times [4][5] are the most direct, at the cost of their delay and
accuracy trade-offs ([§3.1](#31-native-streaming-models)).

## 4. Decision method

| Criterion | Weight | Notes |
|---|---|---|
| English accuracy | High | Only compare within one benchmark |
| Size and GPU memory | High | The GPU is shared |
| Latency, and whether it can be tuned | High | The point of streaming |
| License | Medium | Apache/MIT best; CC-BY needs attribution; NVIDIA Open Model License needs a read |
| Runtime maturity and reuse | Medium | How much glue, and how many runtimes |
| Timing for speaker merge, or native speaker output | **High** (diarization is required) | Real word times, chunk-level stamps, or an integrated speaker-aware model |
| Endpointing | Low–Medium | Turn-taking |
| **Speed (RTFx ≥ 20, pipeline)** | **Threshold only** | ASR + diarizer together ([§7.6](#76-speed-budget-for-the-whole-pipeline)); met by the two ASR models that publish a figure [4][6]; **not evidenced** for the Nemotron ASR models (§3.2) |

### Result

| Rank | Model | Why |
|---|---|---|
| **Primary** | `nvidia/nemotron-speech-streaming-en-0.6b` | Small (600M, ~2–3 GB EST) and the only English-only model of that size with accuracy published at four latency settings: 6.93 WER at 1.12 s, 7.67 at 0.16 s, 8.43 at 0.08 s [1]; punctuation and capitalisation built in [1]. License is NVIDIA's Open Model License — read before adopting. |
| **Same-runtime alternative** | `nvidia/nemotron-3.5-asr-streaming-0.6b` | Same size, multilingual, OpenMDW-1.1 license [2]. Take it if non-English input or the license matters; its English accuracy can't be compared with the primary from the cards (FLEURS vs Open ASR). |
| **Highest accuracy, needs exclusive GPU or Modal** | `mistralai/Voxtral-Mini-4B-Realtime-2602` | Apache-2.0, 5.05 long-form English WER at 480 ms, tunable 80 ms–2.4 s [6]; costs ≥ 16 GB [6] and 13 languages we may not need. |
| **Diarizer (required)** | `nvidia/Nemotron-3-Diarization` | 99.2M, 8 speakers, streaming at 0.32–1.04 s, **lower DER than the other candidates on every dataset the cards share** (DIHARD III 13.18 at 1.04 s vs 20.21 for Sortformer v2.1; evaluation settings not confirmed identical), and the only diarizer with batch-1 RTFx published (38 eager / 164 compiled at 1.04 s) [13][14]; OpenMDW-1.1 [13]. Full comparison in [§7.4](#74-diarizer-candidates-scorecard). |
| **Integrated alternative (≤ 4 speakers)** | `nvidia/multitalker-parakeet-streaming-0.6b-v1` + Sortformer v2.1 | Speaker-tagged text straight from the model, built for overlapping speech, with published end-to-end cpWER [16]; costs one ASR instance per speaker and caps at 4 speakers ([§7.5](#75-the-integrated-option)). |
| **Turn-taking helper** | `nvidia/parakeet_realtime_eou_120m-v1` | 120M with an end-of-utterance token (160 ms median) [3]; not an accuracy choice (9.30 WER, no punctuation). |
| Considered, not chosen | Kyutai 2.6B / 1B | 2.6B: 6.4 WER but 2.5 s delay [4]. 1B: 0.5 s delay and a built-in VAD, but no published WER [5]. Both have derivable token times [4][5], which would make the diarization merge easier. Reconsider the 1B if its accuracy is published or if French is needed. |
| Reference only | Qwen3-ASR-0.6B / 1.7B | Streaming only via vLLM, no timestamps, no English-only variant [8][9]. |

**What would change this call:** a non-English requirement (→ Nemotron 3.5 or
Voxtral); a license objection to NVIDIA's license (→ Nemotron 3.5 on
OpenMDW-1.1, or Voxtral on Apache-2.0); an accuracy requirement the Nemotron
numbers can't meet (→ Voxtral on Modal or an exclusive GPU); evidence that
Nemotron's real latency disappoints on this hardware; or the chunk-level
timing for the speaker merge proves too coarse (→ the integrated multitalker
option or Kyutai).

## 5. Hosting architecture

### 5.1 Reusable shell, pluggable backends (recommended)

One container, `asr-svc`, on the `shared-infra` network:

```
 client ──WS / HTTP──▶ asr-svc ───────────────────────────────────────────┐
                       ├─ API layer:    WebSocket /v1/stream  (live, and files fed fast)
                       │                POST /v1/audio/transcriptions (OpenAI-compatible, file)
                       ├─ Audio layer:  ffmpeg decode → 16 kHz mono PCM16, resample, frame
                       ├─ Session:      per-connection stream state, endpointing, limits
                       ├─ Diarizer:     streaming speaker-activity model, fed the same PCM (§7)
                       ├─ Merger:       attaches speaker labels to text by time → events with `speaker`
                       ├─ Backend iface: load(repo_id, revision) / open_stream(cfg) / feed(pcm) → text events
                       │                  ├─ TransformersBackend (Nemotron-en, Nemotron-3-Diarization; chosen runtime, §5.4)
                       │                  ├─ NemoBackend         (alternative runtime for the same models)
                       │                  └─ VllmBackend         (only if Voxtral / Qwen3-ASR is adopted)
                       └─ Platform:     HF cache volume, auth, OTel, health
```

- The **shell** owns everything that doesn't depend on the model: HTTP/WS
  surface, auth, audio decoding, session limits, model download, health,
  metrics and traces.
- A **backend** is a small adapter chosen by env config
  (`ASR_BACKEND=nemo`,
  `ASR_MODEL=nvidia/nemotron-speech-streaming-en-0.6b`,
  `ASR_MODEL_REVISION=<sha>`). A new model of an existing runtime usually needs
  only config plus a mapping for its latency knob (§5.2).
- The same plumbing — GPU reservation, HF cache volume, pinned-revision
  download, `/health`, OTel — can host other Hugging Face models later.
  That reuse is genuine for the *shell*; it does **not** extend to the
  model-specific code in a backend.
- **The runtime is Transformers ([§5.4](#54-runtime-decision-and-packages)).**
  A single Transformers backend covers the chosen pair. Both
  `NemotronAsrStreamingForRNNT` (the ASR) and
  `Nemotron3DiarizationForAudioFrameClassification` (the diarizer) are in the
  Transformers **releases from 5.18.0**, checked in the library source
  [20][21], so a normal pinned `transformers>=5.18.0` install suffices — no
  git-main dependency. Kyutai has a Transformers variant (`≥ 4.53`) [4] and
  Voxtral Realtime lists `≥ 5.2` [6]; NeMo and vLLM remain the alternatives.
  The cards document incremental streaming through Transformers for both
  models [1][13], but how it performs against NeMo's cache-aware path is not
  stated anywhere and is unverified.
- Optionally register the file route behind litellm; live WebSocket traffic
  would bypass the gateway.

### 5.2 Where a specialized design wins

| Advantage of specialized | Why it matters here |
|---|---|
| **The chunk/context knobs are runtime-specific** | Nemotron's accuracy/latency trade-off is set by `att_context_size` [1]; Voxtral's by `transcription_delay_ms` in its config [6]; Kyutai's delay is fixed in the model [4][5]. A generic "latency" setting has to translate to each, and what it means differs. |
| Best throughput per model | vLLM batches LLM-style streamers across sessions; NeMo's cache-aware path is what the 240-stream claim is measured on [2]. |
| Smaller, simpler image | A NeMo-only image, or a vLLM-only image, is simpler than one carrying both. |
| No leaky abstraction | Endpointing differs: the EOU model emits a token [3], Kyutai 1B has a semantic VAD [5], the Nemotron cards mention none, so the shell's VAD must fill the gap. |

Costs of specialized: one image and API per runtime, duplicated
auth/audio/observability code, and a rewrite when the model changes.

### 5.3 Recommendation

Build the **reusable shell with pluggable backends**, and make the leak
explicit and cheap: the backend interface takes a `StreamConfig` with a
`latency_ms` request that each backend maps to its own knob (or reports the
nearest it supports), and returns text events that the shell treats as
append-only unless a backend says otherwise. (None of the cards says whether a
streaming model can revise text it has already emitted, so append-only is the
assumption to verify first.) Start with **one backend, Transformers**
([§5.4](#54-runtime-decision-and-packages)), which serves both the ASR and the
diarizer; NeMo stays available as an alternative runtime for the same models.
Add `VllmBackend`
only if Voxtral is adopted, which would also require an exclusive GPU or Modal
([§3.4](#34-local-vs-modal)). The diarizer is a second, separate backend slot in
the same shell: it receives the same PCM frames as the ASR and returns
per-frame speaker activity; the **merger** (shell code, not a model) joins the
two streams on time ([§7.2](#72-how-it-fits-into-a-streaming-service)).

### 5.4 Runtime decision and packages

**Decision: Hugging Face Transformers is the runtime** for both
`nvidia/nemotron-speech-streaming-en-0.6b` and `nvidia/Nemotron-3-Diarization`.
Both are in Transformers releases from 5.18.0 and both cards document
incremental streaming through it [1][13][20][21]. This gives one runtime, one
install, one pinned release, and no NeMo image.

Where each fact comes from: **[src]** = read in the Transformers v5.19.0 source
or PyPI metadata; **[card]** = the model card; **[rec]** = our recommendation,
not verified against a source.

**Model runtime**

| Package | Pin | Role | Basis |
|---|---|---|---|
| `transformers` | `>=5.18.0,<6`, exact version in `uv.lock` | Model classes: `NemotronAsrStreamingForRNNT` (ASR), `Nemotron3DiarizationForAudioFrameClassification` (diarizer); processors with `set_num_lookahead_tokens` (ASR) and `set_streaming_mode` (diarizer) | **[src]** [20][21] |
| `torch` | `>=2.5`, CUDA build matching the host driver | Inference. Required by both models' processing code | **[src]** [21] |
| `librosa` | latest compatible | The ASR feature extractor requires `torch` and `librosa` (`@requires(backends=("torch", "librosa"))`) | **[src]** [21] |
| `tokenizers` | `>=0.23.1,<0.24` | Transformers dependency; the ASR processor uses its `DecodeStream` to turn tokens into incremental text | **[src]** [21] |
| `huggingface-hub` | `>=1.31,<2` | Transformers dependency; pinned-revision download and `HF_HUB_OFFLINE=1` after the first pull | **[src]** (PyPI metadata) |
| `numpy` | follow the lock (2.5.2 today) | PCM framing and buffers; confirm it is compatible with the pinned `torch` | **[rec]** |

The streaming glue is already in Transformers: `TextIteratorStreamer` and
`AsyncTextIteratorStreamer` (the latter fits an asyncio WebSocket service) live
in `transformers.generation.streamers` **[src]** [21]. The ASR card drives
streaming by feeding audio chunks to `model.generate` with a streamer after
`processor.set_num_lookahead_tokens(6)` **[card]** [1]; the diarizer card calls
the processor per chunk with `is_streaming=True` and `is_last_audio_chunk=True`
and passes `speaker_cache` between calls **[card]** [13], and those names exist
in the source **[src]** [21]. How the ASR's streamer composes with the
asyncio server is not shown in either source and needs prototyping.

**Service**

| Package | Role | Basis |
|---|---|---|
| `fastapi`, `uvicorn[standard]` | HTTP and WebSocket server (lock: 0.141.1 and 0.52.4); `uvicorn[standard]` brings `websockets` (lock: 15.0.1) | **[rec]**, already used by `crawl-distillation-svc` |
| `python-multipart` | File upload for `/v1/audio/transcriptions` | **[rec]** |
| `pydantic`, `pydantic-settings` | Env config and wire models, per the repo convention | repo convention |
| `shared` (shared-infra) | `shared.auth` for `X-Api-Key`, logging, OTel, correlation IDs | repo convention |
| `httpx2` | Any outbound HTTP, per the repo's standard client | repo convention |

**Audio**

| Component | Role | Basis |
|---|---|---|
| `ffmpeg` (system binary, run as an asyncio subprocess) | Decode and resample uploaded files to 16 kHz mono PCM16; live PCM needs none | **[rec]** |
| `silero-vad` (optional) | Endpointing, only if the diarizer's per-speaker activity can't serve as the speech signal | **[rec]**, not verified |

**Build, test and deploy**

| Component | Role | Basis |
|---|---|---|
| `uv`, Python 3.12 | New workspace member `asr-svc`, `uv sync --frozen --package asr-svc`, as the other services build | repo convention |
| Separate CUDA image and lock check | `torch` and its CUDA wheels are not in the workspace lock today, and `huggingface-hub` is 1.27.0 there against `>=1.31` needed | **[src]** (`uv.lock`, PyPI metadata) |
| NVIDIA Container Toolkit, Compose GPU reservation | GPU access and memory cap | **[rec]** |
| `pytest`, `pytest-asyncio`, a `websockets` client | WebSocket lifecycle tests (start/end/cancel, every timer in §6) | **[rec]** |
| `ruff`, `pre-commit` | Per the repo conventions | repo convention |

**Not needed:** `nemo-toolkit` (and its `Cython`, `packaging`, `libsndfile1`
system packages), `vllm`, and `NeMo-Speech.cpp`, unless the NeMo alternative or
a larger model is adopted later.

## 6. Service design

**API**

- `GET /v1/stream` (WebSocket) — client sends a JSON `start` message (`model`,
  `sample_rate`, `latency_ms`, optional `language`, `max_speakers`), then
  binary PCM16 frames; the server replies with `partial` and `final` JSON
  events (text and times; `final` events also carry `speaker`), a `relabel`
  event if a diarizer revises an earlier speaker, and a `done`. See the
  lifecycle below. Files uploaded to
  `/v1/audio/transcriptions` are decoded and fed to the same stream faster
  than real time, at the model's **highest-delay setting** (1.12 s for
  Nemotron, 2.4 s for Voxtral) because accuracy improves with delay and a file
  has no latency target [1][6]. Their duration is bounded by the model's speed.
- `POST /v1/audio/transcriptions` — OpenAI-compatible multipart upload
  (`file`, `model`, `response_format` = `json | verbose_json | text`).
- `GET /health`, `GET /v1/models`.

**Audio path**: ffmpeg decodes anything to 16 kHz mono PCM16 and splits it into
frames sized to the backend's chunk. Endpointing: the shell runs a VAD for
models without their own, and uses `<EOU>` or the semantic VAD where the model
has one [3][5]. Kyutai reports good behaviour on audio up to 2 hours [4][5];
for the others no session length is stated and a **max session duration** is
enforced.

### Stream lifecycle

**Messages** (JSON text frames; audio is binary):

| Direction | Message | Meaning |
|---|---|---|
| client → server | `start` | Open a session: model, sample rate, latency, `max_speakers`. Must be the first message |
| client → server | binary PCM16 | Audio frames |
| client → server | `end` | No more audio. Server flushes, sends `done`, closes |
| client → server | `cancel` | Abort now; nothing is flushed |
| client → server | `keepalive` | Intentional pause (e.g. mute); resets the transport-idle timer, not the speech-idle one |
| server → client | `started` | Acknowledges `start` with the latency and diarizer preset actually used |
| server → client | `partial` / `final` / `relabel` | Text events; `final` carries an `id` and a `speaker`, and `relabel` names it by `event_id` |
| server → client | `closing` | A timer or shutdown will close the session; carries `reason` (`end`, `idle`, `no_speech`, `max_duration`, `going_away`) |
| server → client | `done` | Everything is flushed; carries audio seconds and the speaker count seen |
| server → client | `session_expiring` | 30 s before the max duration; the client should reconnect |

**Normal end.** The client sends `end` and waits for `done` (with its own
timeout, e.g. 5 s) before closing. On `end` the server (1) feeds trailing
silence at least as long as the model's delay, because streaming models hold
the last words back by that delay (up to 1.12 s for Nemotron [1]; 0.5–2.5 s
for Kyutai [4][5]), (2) flushes the diarizer so the last text gets its speaker
label, (3) emits the remaining `final` events, (4) sends `done`, and
(5) closes with code 1000. No card documents the flush, so the amount of
silence per model must be verified. A client that drops the socket or sends
`cancel` is an **abort**: pending text is discarded and the slot freed at
once.

**Utterance end is not stream end.** A pause detected by an end-of-utterance
token [3], a semantic VAD [5] or the shell's VAD finalizes the current
utterance and leaves the stream open.

**Automatic close.** A session holds GPU state and a slot in
`ASR_MAX_LIVE_SESSIONS`, so every end path releases it in a `finally` block.
Frames arriving is not the same as activity — a quiet room still sends
silence — so there are separate timers (defaults are design choices, not
sourced facts):

| Timer | Fires when | Default | Close code |
|---|---|---|---|
| Start timeout | the socket is open but no `start` arrives | 10 s | 4400 |
| Transport idle | no audio frames and no `keepalive` | 15 s | 4408 |
| Speech idle | frames arrive but the VAD hears no speech | 60 s (off for dictation) | 4408, `reason: "no_speech"` |
| Max duration | hard cap on the session | 1 h (Kyutai reports good behaviour to 2 h [4][5]) | 4413 |
| Dead peer | no pong after the server's WebSocket ping | ping every 20 s, 10 s to answer | 1006 / 4408 |
| Diarizer failure | the diarizer raises during a session | — | 1011, after an `error` event |
| Capacity | a new session would exceed `ASR_MAX_LIVE_SESSIONS` | — | 4429, no session is created |
| Redeploy or shutdown | the service is stopping | — | 1001, after `closing` with the reason `going_away` |

Before closing on a timer the server sends `closing`, flushes exactly as for
`end`, sends `done`, then closes. Settings: `ASR_START_TIMEOUT_S`,
`ASR_IDLE_TIMEOUT_S`, `ASR_SPEECH_IDLE_TIMEOUT_S`, `ASR_MAX_SESSION_S`,
`ASR_PING_INTERVAL_S`. A live client that sends audio much faster than real
time is throttled; file jobs are exempt.

**Platform conventions**

| Concern | Choice |
|---|---|
| Config | pydantic-settings, following the existing services |
| Auth | `X-Api-Key` via `shared.auth` (`hmac.compare_digest`) |
| Wire models | `shared/shared/models/asr.py`, imported by the service and every caller |
| Model storage | `huggingface_hub` download of a **pinned revision SHA** into a named volume; `HF_HUB_OFFLINE=1` after the first pull. Gated repos need an HF token from `.env` |
| Observability | OTel to Tempo; **no transcript text on spans**, only durations, audio length, model id and session counts |
| GPU | Compose GPU reservation with an explicit memory cap; one ASR model and one diarizer resident |
| Dependencies | See [§5.4](#54-runtime-decision-and-packages). `asr-svc` is a separate workspace member with its own CUDA image: the workspace lock has no `torch` and `huggingface-hub` 1.27.0 against the `>=1.31` Transformers needs, so confirm the lock resolves for the other members |
| Limits | `ASR_MAX_LIVE_SESSIONS` and a max session duration, so overload refuses a new session instead of degrading all of them |
| Port | Host port from the free 7034–7039 range in 7000–7099 (proposed **7034**), added to [PORTS.md](../PORTS.md) in the same change; dev stack gets 7434 |
| Deploys | `scripts/deploy.sh`; live sessions drop on redeploy and clients reconnect |

## 7. Diarization (required)

### 7.1 What it is, and why it is required

Diarization answers *who spoke when*: it labels parts of a recording
"Speaker 1", "Speaker 2" and so on so the transcript reads as a conversation.
It does not identify people by name (that is speaker identification); it
separates and consistently labels voices within one recording. Meetings,
interviews and calls are unreadable without it, and summarisation needs to
know who said what, so **every `final` event carries a `speaker`** and the
choice of ASR model is constrained by it ([§3.6](#36-timestamps-and-output-format)).

It works in three stages: (1) detect speech regions and speaker changes;
(2) compute a voice embedding for each region; (3) cluster the embeddings into
speakers. The NVIDIA streaming diarizers instead predict, for every 80 ms
frame, which of N speakers is active, which handles overlapping speech and
runs incrementally [13][14]. Output channels are ordered by each speaker's
first appearance in the audio, which is how a streaming system keeps labels
consistent [13] (stated in a secondary summary of the card; confirm).

### 7.2 How it fits into a streaming service

There are three ways to combine ASR and diarization:

| Path | How | Strengths | Weaknesses |
|---|---|---|---|
| **A. Parallel + merge** (baseline) | The same PCM feeds the ASR and a streaming diarizer. The shell joins "text at time t" with "speaker active at time t" | Modular: any ASR, any diarizer; the diarizer is small (~100M [13]) and adds ~1 GB (EST) | Needs timing for the text; overlapping speech is attributed to one speaker; no published end-to-end accuracy |
| **B. Integrated** | `multitalker-parakeet-streaming-0.6b-v1` takes the mixed audio plus the diarizer's per-speaker activity and outputs speaker-tagged text, **one model instance per speaker** [16] | Built for overlap ("fully overlapped speech" [16]); no merge logic; end-to-end cpWER published [16] | Compute and memory grow with speakers; the card pairs it with Sortformer v2.1, so ≤ 4 speakers [16]; NVIDIA Open Model License; tied to the Nemotron-Speech-Streaming base |
| **C. Offline pass for files** | Run the diarizer in its offline setting over the whole file, merge with the ASR's timed output | Best accuracy: Nemotron-3-Diarization is 12.73 DIHARD III DER offline (30.4 s) vs 13.18 at 1.04 s [13] | Files only; needs the file before it can label |

**How path A works.** The shell stamps every PCM chunk with its absolute time,
and every ASR text event with the time of the chunk that produced it (minus the
model's look-ahead). Each word gets the speaker whose activity was highest over
that interval:

```
 PCM ──▶ ASR  ──▶ text + time ───────────────┐
   └───▶ diarizer ─▶ per-frame speaker activity ─▶ merger ─▶ final {text, speaker, t0, t1}
```

- **Timing resolution is the ASR chunk** (80 ms – 1.12 s for Nemotron, unless
  the runtime exposes token times, which the cards don't document). A speaker
  change inside a chunk can mislabel the words around it.
- **Speaker labels arrive late.** The diarizer's own buffer is 0.32–1.04 s
  [13]. The shell either holds text until the label arrives (adds that delay)
  or emits `partial` with `speaker: null` and sets the speaker on `final`.
  A `relabel` event covers the case where the diarizer later revises a label.
- **End of stream:** the shell flushes the diarizer as well as the ASR
  ([§6](#stream-lifecycle)).

### 7.3 Metrics for choosing a model

| Metric | What it measures | Why it matters here | How to read it |
|---|---|---|---|
| **DER** (diarization error rate) | (missed speech + false alarm + speaker confusion) ÷ reference speech | The headline accuracy | Lower is better. Depends on collar and overlap handling: Nemotron-3's card uses a 0 s collar except CALLHOME (0.25 s) and forced-alignment references for AMI, AliMeeting and NOTSOFAR [13]; pyannote's table uses no collar and counts overlap [18]. Compare within a card |
| **DER by speaker count** | DER on recordings with 1–4 vs 5+ speakers | Our expected speaker count is open | Degrades sharply with speakers: ~9% (1–4) vs ~28% (5–9) on DIHARD III [13] |
| **Speaker counting accuracy (SCA)** | How often the number of speakers is right | A wrong count merges or splits speakers | Higher is better; published only by Nemotron-3 [13] |
| **Streaming penalty** | DER at streaming latency − DER offline | What live use costs | Smaller is better |
| **Input-buffer latency** | Audio the model needs before it can label a frame (excludes compute) | Adds to the delay before a word has a speaker | 0.32 – 1.04 s streaming [13][14] |
| **RTFx at batch 1** | Audio seconds per compute second, one stream | Project guidance ≥ 20 is for the *whole pipeline*, so the diarizer's share comes out of the ASR's budget ([§7.6](#76-speed-budget-for-the-whole-pipeline)) | Higher is better; hardware matters |
| **Max speakers** | Model limit | Meetings can exceed 4 | 4 vs 8 |
| **Size / memory** | Parameters (no memory figure on any card) | Shared GPU | ~0.1B for both NVIDIA diarizers |
| **License / gating** | Terms | | OpenMDW-1.1, NVIDIA Open Model License, CC-BY-4.0 + gated |
| **cpWER** (end-to-end) | Word error rate after concatenating each speaker's words and taking the best speaker mapping | Penalises ASR *and* attribution errors, which DER alone can't | Lower is better. Published only for the integrated path [16]; **no card publishes it for path A** |

### 7.4 Diarizer candidates scorecard

| Metric | `nvidia/Nemotron-3-Diarization` [13] | `nvidia/diar_streaming_sortformer_4spk-v2.1` [14] | `pyannote/speaker-diarization-community-1` (offline) [18] |
|---|---|---|---|
| Parameters | 99.2M | 117M | not stated |
| License | OpenMDW-1.1 | NVIDIA Open Model License | CC-BY-4.0, **gated** (HF token) |
| Max speakers | **8** | 4; degrades at 5+ | no fixed max; `min_speakers` / `max_speakers` settable |
| Streaming | **Yes**: 0.32 / 0.64 / 1.04 s, or 30.4 s offline | **Yes**: 1.04 s and 30.4 s listed | **No**; whole files |
| DER, DIHARD III full | **12.73** offline · **13.18** at 1.04 s · 13.55 at 0.32 s | 19.49 offline · 20.21 at 1.04 s | 20.2 |
| DER, DIHARD III 1–4 spk / 5+ spk | 9.13 / 27.58 offline; 9.47 / 28.65 at 1.04 s | 14.84 / 38.90 offline; 15.09 / 41.42 at 1.04 s | not reported |
| DER, CALLHOME part 2 | 9.10 offline · 10.29 at 1.04 s · 11.32 at 0.32 s | 10.10 · 11.19 at 1.04 s | 26.7 |
| DER, AMI (headset / far-field) | 9.25 / 11.14 offline; 9.48 / 12.80 at 1.04 s | 15.90 / 17.80 offline; 16.67 / 20.57 at 1.04 s | 17.0 / 19.9 |
| Streaming penalty (DIHARD III full, 1.04 s) | +0.45 | +0.72 | n/a |
| Speaker counting accuracy | DIHARD III 81.47 offline → 76.45 at 0.32 s; CALLHOME 91.60 → 88.40 | not stated | not stated |
| RTFx, batch 1 | **38** eager / **164** compiled at 1.04 s; 25 / 113 at 0.64 s; **12.5** / 54 at 0.32 s (RTX PRO 5000, BF16) | RTF 0.093 at 1.04 s → ≈ **10.8×** (EST, 1 ÷ RTF; RTX 6000 Ada) | not stated; runs on CPU by default |
| Runtime | **Transformers ≥ 5.18.0** (a release; the card's "install from source" is out of date [20][21]), NeMo 3.0, NeMo-Speech.cpp [13] | NeMo | `pyannote.audio` |
| Memory | not stated | not stated | not stated |

**Reading the scorecard**

- **Nemotron-3-Diarization is better on every metric the cards share:** lower
  DER on each dataset (DIHARD III full about 35% lower than Sortformer v2.1 at
  1.04 s, 13.18 vs 20.21), more speakers (8), the smaller model, a more
  permissive license, and a published batch-1 speed. The caveat is that the
  two cards' DER settings are not confirmed identical, and each was written by
  the same vendor, so treat the size of the gap as indicative.
- **Speed vs the ≥ 20 guidance:** Nemotron-3 clears it on its own at 1.04 s
  (38 eager) and 0.64 s (25 eager); at 0.32 s it clears it only compiled (54),
  not eager (12.5). Sortformer v2.1's ≈ 10.8× at 1.04 s does not (EST
  conversion, a different GPU). But the guidance is for the whole pipeline,
  so what matters is how much of the budget the diarizer leaves for the ASR
  ([§7.6](#76-speed-budget-for-the-whole-pipeline)). The benchmark GPU is
  Blackwell, ours is an Ampere 3090, so none of these transfers directly.
- **Streaming costs little:** 0.45 DER points for Nemotron-3 going from 30.4 s
  to 1.04 s. Latency vs accuracy is a dial: 13.18 → 13.55 from 1.04 s to 0.32 s.
- **Many speakers hurt:** every model degrades on 5+ speakers (DER about 28%
  for Nemotron-3, 41% for Sortformer v2.1). If meetings routinely exceed 4
  people, 8-speaker support and the speaker-counting accuracy matter more than
  the DER on 2-speaker calls.
- **pyannote community-1** is an offline reference: higher DER than either
  streaming model on the shared datasets and no streaming. Its role is path C
  (files) if an independent offline pass is ever wanted. `pyannote 3.1` is
  superseded by it on the vendor's own table [18].

### 7.5 The integrated option

`nvidia/multitalker-parakeet-streaming-0.6b-v1` [16] is a 600M model built on
the Nemotron-Speech-Streaming base. It takes the mixed mono audio and a
speaker-specific activity signal from a diarizer and outputs that speaker's
words. It runs **one instance per speaker**, so overlapping speech is
transcribed per speaker. Its card pairs it with Sortformer v2.1 (≤ 4 speakers)
at 1.12 s latency, with a Modal example on an A100 [16][17].

| Metric | Value |
|---|---|
| cpWER, with Sortformer v2 diarization, 1.12 s | AMI IHM **21.26** · AMI SDM **37.44** · CH109 **15.81** · Mixer 6 **23.81** [16] |
| Single-speaker WER (average, with `single_speaker_mode`) | 7.44 vs 7.16 for the Nemotron-Speech-Streaming baseline [16] |
| License | NVIDIA Open Model License [16] |
| Timestamps / memory | Not stated [16] |

These cpWER figures are the only end-to-end numbers in the evidence: they say
that speaker-attributed words in meeting-style audio are roughly 2–5× worse
than single-speaker WER (7.44; 15.81 to 37.44 above), which no diarization-only table reveals. They are
for the integrated path; **path A has no published cpWER**, so its end-to-end
accuracy is the largest unknown in this section.

### 7.6 Speed budget for the whole pipeline

The ≥ 20 guidance is applied to one live session end to end. ASR and diarizer
share the GPU, so their loads add (EST, arithmetic):

```
GPU load per stream  =  1 / RTFx
1 / R_pipeline  =  1 / R_asr  +  1 / R_diar          (ASR + diarizer)
R_asr needed    =  1 / ( 1/20  −  1/R_diar )
```

At 20× one stream may use **5%** of the GPU. The diarizer's share comes out of
that, and the ASR gets the rest:

| Diarizer setting [13] | Diarizer RTFx (batch 1) | Share of the 5% | **ASR RTFx needed** |
|---|---|---|---|
| 1.04 s, compiled | 164 | 0.6% | **≈ 23×** |
| 1.04 s, eager | 38 | 2.6% | **≈ 42×** |
| 0.64 s, compiled | 113 | 0.9% | ≈ 24× |
| 0.64 s, eager | 25 | 4.0% | ≈ 100× |
| 0.32 s, compiled | 54 | 1.9% | ≈ 32× |
| 0.32 s, eager | 12.5 | 8.0% | **impossible**: the diarizer alone fails 20× |
| Sortformer v2.1, 1.04 s [14] | ≈ 10.8 (EST from RTF 0.093) | 9.3% | **impossible** |

**What this means**

- **Yes, the diarizer raises the ASR requirement:** from 20× to about 23× (compiled
  diarizer, 1.04 s) or 42× (eager). Run the diarizer compiled if the
  ASR's speed is tight. Sortformer v2.1 would not fit in the 20× budget at
  all, which is another point for Nemotron-3-Diarization.
- **Latency is a separate budget.** The diarizer's input buffer (0.32–1.04 s
  [13]) delays the speaker label, not the throughput; it does not enter this
  table.
- **Path B scales with speakers.** With one ASR instance per speaker [16],
  `1/R_pipeline = n/R_asr + 1/R_diar`; four speakers with a compiled 1.04 s
  diarizer need an ASR of about 91×.
- **Concurrent streams add up:** `N` streams use `N × 5%` at exactly 20×, so
  ten streams would use half the GPU. Batching improves aggregate throughput
  well beyond this (the card reports 581 eager / 865 compiled at batch 32
  [13]), so the table is conservative for many streams.
- **Not transferable as measured:** the diarizer figures are from a Blackwell
  RTX PRO 5000 [13]; a 3090 and the ASR's real speed are unknown, and the
  primary ASR has no published speed ([§3.2](#32-speed)).

### 7.7 Result

| Decision | Choice | Why |
|---|---|---|
| **Diarizer** | `nvidia/Nemotron-3-Diarization`, `low_latency` (1.04 s), with `very_low_latency` (0.64 s) as the dial if labels must arrive sooner | Best DER of the candidates on every shared dataset, 8 speakers, ~100M, OpenMDW-1.1, clears the speed guidance at both 1.04 s and 0.64 s [13]. Released 2026-09, so it has the least outside evidence |
| **Baseline path** | **A**: Nemotron streaming (ASR) + Nemotron-3-Diarization, merged on time in the shell | Modular and cheap; works with whichever ASR is chosen; files use path C's offline setting |
| **Contender** | **B**: multitalker Parakeet + Sortformer v2.1 | Choose it if overlapping speech dominates, ≤ 4 speakers is enough, and the per-speaker compute is acceptable; its published cpWER is the only end-to-end evidence |
| **Decided only after** | Whether chunk-level timing is good enough for path A | If not → path B, or an ASR with token times (Kyutai) [4][5] |

### 7.8 Costs and difficulties

- **Extra GPU memory and compute:** ~1 GB (EST) for the diarizer; path B
  multiplies the ASR cost by the number of active speakers.
- **Latency:** the diarizer adds 0.32–1.04 s before a word has a speaker [13];
  the end-to-end delay is about ASR delay + diarizer buffer unless text is
  emitted before it is labelled.
- **Relabelling:** a streaming diarizer can revise a label as it learns a
  voice; clients must tolerate `relabel` events.
- **Speaker limits:** 4 or 8, with DER about 3× worse above 4 [13]. The
  expected number of speakers is an open requirement.
- **Overlapping speech** is assigned to one speaker in path A.
- **Scoring is not portable:** DER depends on collar, references and overlap
  handling [13][18], so numbers from different cards are not directly
  comparable.

## 8. Alternative considered: simulated streaming

An offline model can be made to *feel* streaming by re-running it on a rolling
buffer every step, and committing only the text that two consecutive runs agree
on (LocalAgreement-2, from Whisper-Streaming [11][12]). It was dropped as the
design's focus because:

- **Compute scales with the buffer.** Each pass re-processes the whole buffer,
  so the worst case is about buffer length ÷ step times real time: ~10× with
  a 10 s buffer and a 1 s step, ~20× at a 0.5 s step (about half that on
  average while the buffer fills; EST, arithmetic), versus ~1× for a native
  streamer that processes each frame once [1].
- **Latency is higher.** Committed text lags by about two steps plus the
  model's pass time. Whisper-Streaming measured 3.27 s average latency at a
  0.5 s chunk, and 3.62 s at 1.0 s, on Whisper large-v2 on an A40 [11].
- **Accuracy costs a little.** On the same measurements English WER went from
  7.9 offline to 8.0–8.5 streamed [11]. There is no published equivalent for
  Parakeet.
- **It needs word timestamps** from the offline model to trim the buffer, and
  not all do.

It remains available as a fallback to give a non-streaming model a live path;
the shell's backend interface leaves room for it.

## 9. Open questions and risks

1. **Latency and speed on this hardware are unmeasured, and the pipeline
   needs more than the ASR alone** (§7.6: ASR ≥ ~23–42× once the diarizer's
   share is deducted). The NVIDIA numbers
   are chunk sizes and a datacenter-GPU concurrency claim [2]; the Kyutai and
   Voxtral RTFx figures are leaderboard throughput [4][6]. Nothing measures a
   single live stream on a shared 3090, and **the primary has no published
   speed figure at all** (§3.2), so the ≥ 20 guidance is unconfirmed for it.
   This is the largest risk.
2. **Diarization end-to-end accuracy is unpublished for the baseline path.**
   Only DER (diarizer alone) and, for the integrated path, cpWER are published
   [13][16]. Path A's combined accuracy, and whether chunk-level timing is good
   enough, cannot be established from external evidence.
3. **Nemotron-3-Diarization is new** (released 2026-09; the card was the only
   source read) and was benchmarked on a Blackwell GPU; an Ampere 3090 is
   listed as supported [13].
4. **GPU contention with Ollama.** The 27B model plus the embedding model
   leaves ~0–2 GB. Needs a memory cap on the ASR container and an Ollama
   `keep_alive` policy.
5. **Licenses.** NVIDIA's Open Model License (Nemotron en, EOU) must be read
   before adoption; OpenMDW-1.1 (Nemotron 3.5) was not read; Kyutai is CC-BY
   (attribution); Voxtral is Apache-2.0 with a clause against infringing
   third-party rights [6].
6. **Transformers streaming path is unproven for this service.** The method
   names exist in the source and the cards show usage, but throughput and the
   asyncio integration are unmeasured; Transformers 5.x is also a new major
   version (pinned to `<6`). NeMo is the fallback runtime.
7. **VRAM figures are estimates** except Voxtral's; ±50% (§3.3).
8. **Timestamps are weakly documented** (§3.6) and diarization needs timing;
   see risk 2.
9. **Accuracy is not comparable across cards.** The cards use different
   benchmarks (§3.1); the Nemotron-en vs 3.5 question is open.
10. **Transcript privacy.** No transcript text in logs or traces; if Modal is
   used, audio leaves the machine.
11. **Consumers are unconfirmed, and so is the expected speaker count.** Voice input, mic in the chat UI and file
   ingestion are possible users, not agreed requirements.
12. **Vendor-authored numbers.** Every T1 figure comes from the model's own
   authors; one third-party report of a much worse WER for a low-latency
   streaming mode on a technical recording (T2, [22]) suggests real audio can
   be harder than the leaderboards.

**Follow-ups when this is built** (not part of this doc): a service README
(API, outbound calls, flow); a [PORTS.md](../PORTS.md) entry; the services and
exported-interface tables in `CLAUDE.md` if the service joins the
`shared-infra` network; hermes' "Dependencies on shared-infra" table if it
becomes a consumer; litellm registration if the file route goes through the
gateway.

## 10. Considered and excluded

Whisper (large-v3-turbo, distil-large-v3.5), offline Parakeet-TDT (v2, v3),
Granite-Speech, Cohere Transcribe, Canary-Qwen and Moonshine were looked at
early and excluded: none is a native streamer. Offline Parakeet-TDT-v2 [10] remains the obvious choice if a
separate batch-file backend is ever wanted.

## 11. Sources

Accessed 2026-10-13. Tiers per the table at the top.

**Model cards and papers (T1)**

1. [nvidia/nemotron-speech-streaming-en-0.6b](https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b)
2. [nvidia/nemotron-3.5-asr-streaming-0.6b](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b)
3. [nvidia/parakeet_realtime_eou_120m-v1](https://huggingface.co/nvidia/parakeet_realtime_eou_120m-v1)
4. [kyutai/stt-2.6b-en](https://huggingface.co/kyutai/stt-2.6b-en)
5. [kyutai/stt-1b-en_fr](https://huggingface.co/kyutai/stt-1b-en_fr)
6. [mistralai/Voxtral-Mini-4B-Realtime-2602](https://huggingface.co/mistralai/Voxtral-Mini-4B-Realtime-2602)
7. [Voxtral Realtime (arXiv 2602.11298)](https://arxiv.org/abs/2602.11298) (abstract only; no WER, parameter or memory figures there)
8. [Qwen/Qwen3-ASR-0.6B](https://huggingface.co/Qwen/Qwen3-ASR-0.6B)
9. [Qwen/Qwen3-ASR-1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B)
10. [nvidia/parakeet-tdt-0.6b-v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) (offline model; cited only in §10)
11. [Macháček, Dabre, Bojar — *Turning Whisper into Real-Time Transcription System* (arXiv 2307.14743)](https://arxiv.org/abs/2307.14743) (T1 paper; figures from Tables 1–3 of the full PDF, Whisper large-v2 + faster-whisper on an A40, ESIC English dev set)
12. [ufal/whisper_streaming README](https://github.com/ufal/whisper_streaming) (T1: the project's own docs)
13. [nvidia/Nemotron-3-Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization)
14. [nvidia/diar_streaming_sortformer_4spk-v2.1](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1)
15. [Modal — web endpoints and WebSockets](https://modal.com/docs/guide/webhooks)
16. [nvidia/multitalker-parakeet-streaming-0.6b-v1](https://huggingface.co/nvidia/multitalker-parakeet-streaming-0.6b-v1)
17. [Modal example — Parakeet multi-talker speech-to-text](https://modal.com/docs/examples/parakeet_multitalker)
18. [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1)
20. [huggingface/transformers v5.18.0 release notes](https://github.com/huggingface/transformers/releases/tag/v5.18.0) — lists "Nemotron 3 Diarization" under new models (PR #49056); released 2026-09-30 per PyPI.
21. [transformers `modeling_auto.py`, tags v5.17.0 / v5.18.0 / v5.19.0](https://github.com/huggingface/transformers/blob/v5.19.0/src/transformers/models/auto/modeling_auto.py) — read directly: v5.18.0 and v5.19.0 map `nemotron_asr_streaming` → `NemotronAsrStreamingForRNNT` and `nemotron3_diarization` → `Nemotron3DiarizationForAudioFrameClassification`; v5.17.0 has no Nemotron-3-Diarization entry. The same tag's Nemotron processing and feature-extraction modules and `generation/streamers.py` were read for the package details in §5.4.

**Other (T2; not used for ranking)**

22. [localvoxtral issue #907 — streaming speech models to bench beside Voxtral and Nemotron](https://github.com/T0mSIlver/localvoxtral/issues/907) and [OpenWhispr, Parakeet vs Whisper vs Nemotron](https://openwhispr.com/blog/parakeet-vs-whisper-vs-nemotron) — discovery sources and a third-party report of a streaming mode scoring far worse on real audio; seen only in search summaries, not read in full.

**Local facts** (this host, 2026-10-13): GPU from `nvidia-smi`; Ollama models
from `ollama list`; context length from the Ollama systemd override;
`LOCAL_LLM_MODEL` from `.env`; port availability from [PORTS.md](../PORTS.md).

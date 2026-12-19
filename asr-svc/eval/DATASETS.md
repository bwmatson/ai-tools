# Datasets

The sets `config.toml` pins, with licence and attribution. Each section is named by the hub id and
carries the pinned revision; keep it in step with `config.toml` (`tests/test_pins.py` checks).
Card facts were read from the hub's dataset metadata (licence, gating, features, splits).

## talkbank/callhome

- Revision: `17c8a153215aa7c50b805078fd6284ba81c2fc47`
- Configuration and split: `eng`, `data` (140 recordings)
- Columns: `audio`, `timestamps_start`, `timestamps_end`, `speakers`; no transcript, so it scores DER only
- Licence: CC BY-NC-SA 4.0 (non-commercial; research evaluation only)
- Gating: gated (automatic approval). Accept the terms once per account on the dataset page, then set `HF_TOKEN`.
- Attribution: CALLHOME American English corpus from TalkBank, processed for diarization by
  `diarizers-community` (https://huggingface.co/datasets/talkbank/callhome).
- Card checked: 2026-10-22

## diarizers-community/ami

- Revision: `8cdaae2eaf968f3b000b6eb1204ab9b8db006ed0`
- Configuration and split: `ihm`, `test` (16 recordings)
- Columns: `audio`, `timestamps_start`, `timestamps_end`, `speakers`; no transcript, so it scores DER only
- Licence: CC BY 4.0
- Gating: not gated
- Attribution: The AMI Meeting Corpus (Carletta et al., University of Edinburgh and partners),
  processed for diarization by `diarizers-community` (https://huggingface.co/datasets/diarizers-community/ami).
- Card checked: 2026-10-22

## diarizers-community/voxconverse

- Revision: `3acfa1b45ca4b7419aee999d67d94c617f9c9d47`
- Configuration and split: default (none named), `test` (232 recordings)
- Columns: `audio`, `timestamps_start`, `timestamps_end`, `speakers`; no transcript, so it scores DER only
- Licence: CC BY 4.0 (the card's tag; the clips are extracted from YouTube videos)
- Gating: not gated
- Attribution: VoxConverse (Chung et al., University of Oxford VGG), processed for diarization by
  `diarizers-community` (https://huggingface.co/datasets/diarizers-community/voxconverse).
- Card checked: 2026-10-22

## openslr/librispeech_asr

- Revision: `71cacbfb7e2354c4226d01e70d77d5fca3d04ba1`
- Configuration and split: `clean`, `test` (2620 utterances)
- Columns: `audio`, `text` (plus `file`, `speaker_id`, `chapter_id`, `id`, unused)
- Licence: CC BY 4.0
- Gating: not gated
- Attribution: LibriSpeech, Panayotov, Chen, Povey and Khudanpur, ICASSP 2015, from LibriVox
  recordings (https://huggingface.co/datasets/openslr/librispeech_asr).
- Card checked: 2026-10-22

### Not pinned: a long-form set

Checked 2026-10-22 and left out, because neither card allows a licence to be recorded:

- Earnings22 (`distil-whisper/earnings22`, revision `0a034f9ed86d33a3859d9025d3e621cf243773ab`):
  not gated, but the card carries no licence tag. `chunked` is 57,391 segments (about 24 GB
  download) and `full` is 125 calls of about 119 hours (1.9 GB, test split only). Without a
  licence, `config.toml` cannot record one, so it is not pinned.
- TED-LIUM (`LIUM/tedlium`): the hub answers an anonymous request with an authentication error, so
  its licence, gating and size could not be read; not pinned.

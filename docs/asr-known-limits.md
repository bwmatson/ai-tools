# ASR known limits

## How to read this

Each row is a condition the evaluation tool measures (`asr-svc/eval/`), with a stable id: a
dataset (its hub id and its configuration), a measure (`wer` or `der`) and, for DER, the true
speaker count. `Streaming` and `File route` hold the numbers of the run named in `Run`;
`python -m eval limits --run <dir> --write` refreshes those three columns and adds rows for
conditions it has not seen.

`Status` is a person's decision, one of `undecided`, `fix`, `accept` or `needs a different
model`. Every row starts as `undecided`, and the tool never changes `Status` or `Notes`.

| Condition | Streaming | File route | Run | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| diarizers-community/callhome/eng/der/all |  |  |  | undecided |  |
| diarizers-community/callhome/eng/der/2spk |  |  |  | undecided |  |
| diarizers-community/ami/ihm/der/all |  |  |  | undecided |  |
| diarizers-community/ami/ihm/der/3spk |  |  |  | undecided |  |
| diarizers-community/ami/ihm/der/4spk |  |  |  | undecided |  |
| openslr/librispeech_asr/clean/wer/all |  |  |  | undecided |  |
| openslr/librispeech_asr/other/wer/all |  |  |  | undecided |  |

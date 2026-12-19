# Audio fixtures

Two short speech clips for asr-svc's tests (single-speaker and two-speaker). No test fetches anything:
the clips were recorded once from the corpus below and are committed as-is.

- **Corpus:** LibriSpeech (`openslr/librispeech_asr`, `clean` configuration, `validation` split), read English
  speech from public-domain audiobooks.
- **Licence:** CC BY 4.0 (https://www.openslr.org/12). Attribution: V. Panayotov, G. Chen, D. Povey,
  S. Khudanpur, "LibriSpeech: an ASR corpus based on public domain audio books", ICASSP 2015.
- **Format:** FLAC, 16 kHz, mono (the corpus's own format).

| File | Duration | Source file id (speaker) | Text |
|---|---|---|---|
| `single_speaker.flac` | 2.84 s (45 440 samples) | `2277-149896-0003` (speaker 2277) | HE ALSO THOUGHT OF HIS MANAGERIAL POSITION |
| `two_speakers.flac` | 6.60 s (105 600 samples) | `2277-149896-0003` then `6319-64726-0006` (speaker 6319, 3.76 s) | HE ALSO THOUGHT OF HIS MANAGERIAL POSITION / HE KNEW THAT SHE WOULD NOT AWAKE FOR A HUNDRED YEARS |

`two_speakers.flac` joins the two clips back to back (the first speaker's clip, then the second's), with no gap
or overlap, using ffmpeg:

```
ffmpeg -i 2277-149896-0003.flac -i 6319-64726-0006.flac \
  -filter_complex "[0:a][1:a]concat=n=2:v=0:a=1" -ar 16000 -ac 1 two_speakers.flac
```

The first 2.84 s are speaker 2277, the rest speaker 6319.

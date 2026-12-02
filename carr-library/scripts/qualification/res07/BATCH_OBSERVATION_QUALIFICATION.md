# RES-07: independent batch observation scoring

This source-only command pools **already produced** observation annotations. It
never invokes Whisper or Pyannote, authenticates output receipts, validates
spoken language, or certifies model identity or independent runs. Keep the
private manifest and its media and annotations on the user's own computer.

## Run

From the `carr-library` directory on Windows PowerShell, using the existing
Python environment (no application installation):

```powershell
$env:PYTHONPATH = 'src;scripts/qualification/res07'
$manifest = 'D:\RES07\batch.json'
$pin = (Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash.ToLowerInvariant()
python scripts/qualification/res07/score_batch_observations.py $manifest --manifest-sha256 $pin --ffprobe 'C:\ffmpeg\bin\ffprobe.exe' --ffmpeg 'C:\ffmpeg\bin\ffmpeg.exe'
```

On Linux use `PYTHONPATH=src:scripts/qualification/res07` and a separately
recorded manifest SHA-256. FFmpeg and FFprobe are needed only for MOV/MP4.
A fresh hash computed from an untrusted replacement is not evidence that the
replacement was authorized. Record the manifest pin after independent review.

## Manifest contract

The manifest has exactly `schema` (`res07-observation-batch-v1`) and `cases`
(a list of 1–64 objects). Each case has exactly these keys:

- `id`: unique ASCII identifier, at most 64 characters. Use nonprivate IDs.
- `language`: `uk`, `en`, `mixed`, `none`, or `other`.
- `mode`: `manual-uk`, `manual-en`, `auto`, or `multilingual`.
- `condition`: `clean`, `quiet`, `noisy`, `silence`, `sequential`, `overlap`, or `other`.
- `media`, `reference`, `hypothesis`: each is an object containing exactly
  `path` (ordinary relative path below the manifest directory) and `sha256`
  (independently recorded 64 lowercase hex characters).

The annotations use the existing observation contract in
`OBSERVATION_SCORING.md`. A null text/cue/speaker annotation is NOT_RUN, not
zero error. An explicitly empty reference means known silence. Keep synthetic
controls separate from independently reviewed reference and observed output
when interpreting metrics. The labels and provenance fields are declarations,
not authenticated evidence. Repeated inputs are not independent trials. `input_reuse` counts distinct media
digests and distinct (media, reference, hypothesis) digest triples. Repeated
triples are counted explicitly; the pooled metrics still include all declared
cases and must not be interpreted as independent trials.

## Aggregation

The report retains the three file pins, observation origins, media geometry
verification and the compact per-case counts; it omits transcript text, local
paths and speaker labels. It groups cases by language, mode, condition, media
kind, reference/hypothesis origin and language+mode. Pooled WER is total errors
(including zero-reference insertions) divided by total reference words; the
spoken-only WER excludes insertions from zero-reference cases. With no reference
words the rate is null. DER pools speaker milliseconds, not a mean of per-case
rates. Overlap and zero-reference false-alarm time are separate. Cue timing pools
absolute errors over two endpoints per matched cue, counting missing and extra
cues separately. No threshold or pass/fail for acoustic quality is implied.

Input budgets: 256 KiB manifest, 64 cases, 2 GiB unique input bytes, 8 GiB cumulative case input bytes (including reuse) and existing
per-file media/annotation bounds. Files are hash-checked before and after the
batch; this is not a filesystem transaction. Cancelled or changed observations
cannot produce a successful report. Exact result hashes, authorized reference
quality, real engine execution, system offline isolation and NVDA must still
be evaluated separately.

## Regression tests

```
python -m pytest -q -o 'pythonpath=src scripts/qualification/res07' tests/test_res07_minimum_edit_trace.py scripts/qualification/res07/test_score_batch_observations.py
```

Synthetic PCM and MOV tests establish metric arithmetic and input admission,
not recognition accuracy. Video tests require installed FFmpeg/FFprobe.

## Video speaker-label repeatability

`score_speaker_repeatability.py` accepts two pinned hypothesis annotations for
the same MOV/MP4 as well as PCM WAV. For video supply both `--ffprobe` and
`--ffmpeg` pointing to trusted local tools. It reuses the bounded video snapshot
and actual PCM frame verification; header-only probing is insufficient.
The original PCM result remains compatible. Aligned and literal label
disagreement measure repeatability, not identity, accuracy or independent runs.

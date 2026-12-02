# RES-03 — strict MP3 gapless runtime qualification

Status: 2026-12-01; Linux FFmpeg 7.1.5 **FAIL** for exact decoded geometry;
Windows FFmpeg 9.1 pinned runtime **NOT_RUN**. This is an opt-in runtime probe,
not a new encoder or a change to the authoritative PCM timeline.

## Scope and relationship to existing work

Base: `72e6a5c066e3ed791d8d97134aefd65510379d12`.
Assembled snapshot (#251): `999f2a4b21bdc2db83adc4f9f7f1f1243bfcb76d`.
The probe reuses `audio.ffmpeg.transcode`. Preserve the input-retaining
encoder (#426), chapter metadata and ID3v2.3 handling (#595), Ogg/Opus
navigation (#602), and the PCM/interchange distinction (#453). This does
not change production recipes, cache keys, audio data, or runtime locks.
No LAME CLI fallback is proposed.

## Reproduced boundary and source evidence

The old control master contains 7,278,941 PCM frames at 22,050 Hz. FFmpeg
7.1.5 decodes its MP3 export to 7,278,959 frames. Direct encoding outside
Studio reproduces the same extra 18 samples. In the generated Info tag:
12,640 MPEG-2 frames x 576 samples minus encoder delay 576 minus stored
padding 1,105 equals 7,278,959. The independent LAME 3.100 CLI produces
the same MPEG frame count and delay but stores padding 1,123, and decoding
with the same FFmpeg yields exactly 7,278,941.

The discrepancy is in the old FFmpeg MP3 muxer's trailing-padding
accounting, not chapter timestamps or the canonical WAV.

- [FFmpeg n7.1.5 mp3enc.c](https://github.com/FFmpeg/FFmpeg/blob/n7.1.5/libavformat/mp3enc.c#L371):
  blob `5695eeec9ed10ed5ed1e42b6accf3dd0c23f88fb`; packet side-data
  padding replaces the previous value.
- [Upstream fix PR 23993](https://code.ffmpeg.org/FFmpeg/FFmpeg/pulls/23993):
  [merged change announcement](https://www.mail-archive.com/ffmpeg-cvslog%40ffmpeg.org/msg75707.html);
  accumulates padding spanning packets and adds decoder delay once.
- [Pinned upstream source](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/libavformat/mp3enc.c#L392):
  blob `4ea54f72c3b31570cf3d8002bd84064a21132daf`; the corrected
  accumulation and final delay addition are already present.
- The base and assembled `packaging/audio-runtime/source-lock.json`
  are identical (blob `53ab236497ca4644713a86714317198853ac9e17`).
  They pin the FFmpeg 9.1 Windows archive and executable hashes, not the
  Linux runtime used here.

Source inspection does not qualify the binary; no runtime lock was modified.

## Measured evidence

The script generates 432 distinct cases (6 same-rate MP3 rates, 2 channel
layouts, 18 boundary lengths per codec frame size, with and without two
Unicode-labelled chapters). It decodes to WAV and checks actual PCM frame
count, rate, channels, source SHA-256, chapter titles and chapter timing
within 0.501 ms. The rate 96 kHz requires resampling and is deliberately
excluded from this same-rate contract. This is not a PCM-value equality
test for a lossy codec.

| Runtime / selected source configuration | Exact geometry and metadata | Failed exact geometry |
| --- | ---: | ---: |
| FFmpeg 7.1.5, working base | 288/432 | 144 |
| FFmpeg 7.1.5, assembled candidate | 288/432 | 144 |
| Pinned FFmpeg 9.1 Windows, full source | NOT_RUN | NOT_RUN |

Each configuration preserved the source WAV hash in 432/432 cases and
passed chapter titles and timing in all 216 chaptered cases. The maximum
chapter boundary error was 0.5 ms. Extra samples in failing short cases
were 1, 28, 29, 30, 45 or 46. These are overlapping executions of one
matrix, not separate defects.

The 144 failures represent 72 distinct PCM geometries when chapter
presence is removed. Independent direct FFmpeg vs LAME CLI encoding of
those 72 cases reproduced 72 old-FFmpeg discrepancies and 72 exact
LAME results using the same FFmpeg decoder. The padding difference
accounted for every discrepancy. An additional 25 actual control-scene
WAVs (master and 24 chapters) gave 3 old-FFmpeg discrepancies, 25/25 exact
LAME results and 25/25 unchanged source hashes. These diagnostics
are not a replacement product backend.

The local component harness executed the exact selected transcode,
run_ffmpeg, wav_info and destination functions from each source contour
with real filesystem/codec operations, earlier reviewed supporting
models/jobs and a controlled POSIX process-owner substitute. Full
product import and native Windows process ownership were NOT_RUN.

Probe Git blob: `01a6514a86994bce97aef2b08862dcc6125bb26f`.
Linux binary SHA-256:
FFmpeg `e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a`;
ffprobe `cefc5f81c0b18429cdbf8fa5a89e1e9c759235e10f93f9b329ff1b2fdff26f46`.
The full per-case reports remain independent evidence artifacts.

## Repeat with the installed pinned runtime

From an existing product source environment (no final compilation or
installation required), with the actual approved local executable paths,
run the following as a single PowerShell command after adapting paths:

```powershell
python scripts/probe_mp3_gapless.py --ffmpeg C:\Tools\FFmpeg\bin\ffmpeg.exe --ffprobe C:\Tools\FFmpeg\bin\ffprobe.exe --source-lock packaging/audio-runtime/source-lock.json --report mp3-gapless-qualification.json --workers 2
```

The optional source-lock argument verifies sizes and SHA-256 for both
binaries before executing either. A mismatch fails admission; omitting
the argument yields a diagnostic report, not a pinned-runtime receipt.
The script refuses to overwrite an existing report. It exits 1 if any
case fails and retains each failure in JSON. Synthetic lock checks:
matching binaries accepted, same-size wrong hash rejected, wrong size
rejected.

Retain the exact source SHA, executable hashes and JSON with the release
evidence. Do not waive a nonzero decoded-frame difference or claim all
players are gapless even when this particular decoder passes. Do not
modify the WAV master, clip timing, SRT or canonical timeline to compensate
for an MP3 encoder defect. Reuse the pinned corrected FFmpeg runtime;
qualify that binary first. If it still fails, report the exact cases.

Real cloned voices, listening assessment, native keyboard/NVDA, full
pytest, complete Studio rendering and pinned Windows runtime remain
NOT_RUN in this evidence. No final build/install or canonical merge.

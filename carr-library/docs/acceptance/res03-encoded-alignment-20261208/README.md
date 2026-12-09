# RES-03 — public episode encoded waveform qualification, 2026-12-08

DONE for the historical public Piper fixture only. Source e25f989d6c23f5372966e2471d205ca8d10e7f0c, [CI 48009944062](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48009944062), Windows and Linux source tests and real offline public speech. The independent receiver used Python 3.13.5, NumPy 2.3.5, FFmpeg/FFprobe 7.1.5. No application installation, private inputs or new inference in the receiver.

Download the two original artifacts (not re-zipped): [Linux 16145930791](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48009944062/artifacts/16145930791), [Windows 16145583573](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48009944062/artifacts/16145583573). Save them as res03-e25-linux.zip and res03-e25-windows.zip. The script pins both SHA256 digests and the source revision.

```sh
OPENBLAS_NUM_THREADS=1 python -B replay_encoded_alignment.py res03-e25-linux.zip res03-e25-windows.zip
```

Actual exit 0; script Git blob 724fb93e568cc6755c5c6236e713aaf0ab058f9a.

| Evidence | Linux | Windows |
|---|---:|---:|
| Source tests (66 controller + 43 MP3 + 17 clone admission + 16 receipt + 10 stems) | 152 PASS | 152 PASS |
| WAV and seekable MP3 decoded frames | 5770737 | 5706490 |
| Dialogue waveform correlation, minimum over 48 stereo intervals | 0.9996226305324736 | 0.9996326627398119 |
| Nonseekable pipe decoded frames | 5770991 | 5707055 |
| Extra nonseekable frames | 254 | 565 |
| Nonseekable extra milliseconds at 24 kHz | 10.583333 | 23.541667 |
| File-mode decoded prefix equals pipe prefix byte for byte | yes | yes |
| Negative controls rejected | 5/5 | 5/5 |
| WAV integrated LUFS / true peak dBTP | -16.53 / -0.50 | -16.51 / -0.47 |
| MP3 integrated LUFS / true peak dBTP | -16.97 / -0.92 | -16.96 / -0.82 |

The negative controls are muted audio, swapped stereo channels, a 480-frame shift, reverse and one extra frame. Correlation >=0.99 is a diagnostic threshold chosen for this exact fixture, not a normative MP3 or listening standard. The pipe limitation is an FFmpeg 7.1.5 observation for the same bytes, not a proven product bug: the file path decode remains exact. Do not equate exact file-based timing with nonseekable decoder behavior. WAV/MP3 sample/true-peak and LUFS were independently remeasured; 12 values matched the recorded receipts. The configured master processing is 50% wet, so do not equate the effect ceiling with a hard final true-peak target.

All seven independent replay scripts ran successfully locally on the public artifacts; only the new encoded-alignment script is added here. The other receiver checks include archive/hash, chapter and subtitle geometry, MP3 and stem receipts, source and take ledger, and loudness. 49 actual production syntheses plus 3 preparation syntheses per OS; 247 estimated avoided calls, not a measured no-cache run.

NOT_RUN: actual two authorized clone profiles, subjective listening and prosody, native keyboard, NVDA, final application install. No new product inference on the documentation branch base 1061a7fe9e83081e4e6c5923bf7a8a75970c161b is claimed.

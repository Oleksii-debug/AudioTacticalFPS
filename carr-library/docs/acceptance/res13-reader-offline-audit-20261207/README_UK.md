# RES-13 — незалежна перевірка збережених EPUB/DAISY, 2026-12-07

DONE (вузький контракт): незалежна offline-декодація вбудованих MP3 та звірка SMIL, вхідних SHA і збережених PCM. Це не приймання відтворення в читачі.

- Source run: [47855154698](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47855154698), job 146754000500, SHA f80e8038cc4f9d720807db42d62dac28c37e5eb6, product tree 7c8ca1216a7ecc4ee747a46d0845e0d481b38378.
- [Artifact 16075832044](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47855154698/artifacts/16075832044), ZIP SHA256 c3b4cba55138c52c59e985334721f226dfeb9ea0869cc3c6779eb33abe07dcbe, 43 files.
- Thorium 3.5.1 (independent); FFmpeg local 7.1.5-0+deb13u1. No final Resonance install or build.
- HEAD inspected 005cac12a10121581295e7664aabc9d3f02b3bad; four source blobs identical to run (clips 4884247a30315b7a0f8bdbbd67bb9f7361fb149c, daisy 90fb6c7cddf5dbb0ef0b1e9296db9cd61aa7dbda, publishing 1d60af5e4356ea07b5fa776b935362ea5a528d21, production 62e3227c0a1b2edbf1d2f99d76e44b8d27826c1b). This is not a full-tree identity claim.

## Actual independent observations

All six archives match the exact manifest SHA256 and import/playback observations. Each format has three cases. All six imported/opened; all twelve baseline/fallback reader PCM captures are entirely zero. Both independent PulseAudio controls contain nonzero PCM and their original 440Hz checks passed. No reader sink-input is recorded at any sampled instant. Every archive contains decodable nonzero MP3 and exact SMIL interval boundaries matching the manifest. Narrated WAV and MP3-render cases (both formats) share payload SHA256 66afc8a13c81a0b5bbef4d3fa532f41056a2726951c8536a545689e3599d3431, 19631 decoded mono frames at 24kHz, per-interval RMS 1424.74 / 0.31 / 1424.74 / 1424.73. Retained clip (both formats) SHA256 67f5b0b4bef970485f773bd557617e4be18dba88ee97683657703e118f2cee5d, 24239 frames, RMS 637.16. PCM peak 2016 in all six. Extra decoded tail is not claimed to be audible in a reader. Four negative archive mutations (changed archive, changed timing, nonzero baseline PCM, zero positive control) were rejected by local audit.

Reproduction: download original artifact ZIP, run Python 3.11+ with FFmpeg on PATH, without -O:
```bash
python audit.py github-actions-artifact-16075832044.zip
```

## Remaining failure

Playback FAIL 6/6; do not infer invalid MP3 or broken export from this alone. The fixture duration is only 0.8 or 1.0 seconds; the existing diagnostic starts recording after the title is observed, a further 1s sleep, focus and setup. It can miss early automatic playback. This is a confirmed observation-window design gap, not established root cause. Electron GPU/zygote errors are present in all six logs, but may be generated during group termination: no causal conclusion. Next use a distinct longer positive-control publication (at least 15s), start monitor before reader launch, explicitly separate opening and play attempts, retain actual process exit and routing timelines. Retain all six short cases and historical FAIL. Do not disable sandbox or modify user profile. Actual independent text/audio timing, human listening, physical keyboard, physical Braille and current HEAD NVDA NOT_RUN.

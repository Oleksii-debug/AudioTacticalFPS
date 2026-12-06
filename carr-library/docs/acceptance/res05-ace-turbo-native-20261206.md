# RES-05 — actual ACE-Step Turbo CPU qualification, 2026-12-06

DONE (short actual inference, not listening or long neural continuity). Exact candidate `c85b11ecc1f0b23ca745857e79a4d59d0e8b3204`, [PR 2758](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2758), merged as `d957c60855af40c0c0622c1c290d5eb1b38c5f3b`. [Original job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47678578855/job/146174023572), [artifact 16000276968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47678578855/artifacts/16000276968), independently downloaded and ZIP SHA-256 verified: `35be5a9abf110249c0c902fc28eb934ede35fbf823140f06c18b247bd735018b`. Earlier failed PR 2744 remains historical evidence.

Exact upstream source `ca1e85fe9430179831e6bc6be790c332190a3866`; model revision `19671f406d603126926c1b7e2adc169acbcade22`. Manifest `c152b3c9c03916501760ec2681bbd1e87011c2ed504926d5d77fe4cbeaecc8b1`, 37291 files, 7930553955 bytes. Test-only authorization, no redistribution clearance. Linux, Torch 2.10.0+cpu, 4 threads, 8 steps, 100 BPM, seed 42, original instrumental piano and strings. OS network namespace isolated during render; networked preparation separately.

| Metric | Actual |
|---|---:|
| staging regression methods | 8 PASS |
| first 10-second checkpoint | 480000 frames |
| cancellation | PASS |
| retained chunk reuse | PASS |
| final audio | 528000 mono PCM16 frames at 48000 Hz (11 s) |
| first elapsed | 208.597381413 s |
| resume elapsed | 361.208517701 s |
| total real-time factor | 51.800536283090906 |
| peak child RSS | 14459460 KiB |
| integrated loudness | -22.9 LUFS |
| true peak | -3.59 dBTP |

First chunk SHA-256: `545733c2fb5311df9b7c576b7195e5bab0bfbab8a0f67780625a8a3d57aabe34`.
Final SHA-256: `7bf1cbbe29da589fb852070aa240f588852a68f5171b6fa60ae10e09d24aab72`.

The production ACE-Step adapter renders independent bounded windows with shared prompt and sequential seeds, not audio-conditioned continuation. A successful concatenation does not establish musical continuity. NOT_RUN: long neural composition, listening, Windows native control, NVDA, merged-head rerun, distribution clearance. No weights/audio/production manifest exported.

Reproduction: follow exact `.github/workflows/res05-acestep-turbo-inference.yml` at the tested SHA, including pinned source staging, tensor-only loading and isolated render. The separate long-window qualification must retain these distinctions.

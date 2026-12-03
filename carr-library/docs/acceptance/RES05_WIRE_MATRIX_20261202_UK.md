# RES-05 — матриця фактичного MIDI clock, 2026-12-02

DONE (scope of PR #1305): merged 6060bb4972715b9599ecaa3f534c51858a21fe97. Candidate tested 559745a583392366603f69277b91aad1c11590ea, exact-source run https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46964415880. Linux 865 + 618 + 12 native PASS, Windows 864 + 600 PASS, 23 SKIP, 0 FAIL, 2959 PASS total. All 7 changed Git blobs match the tested candidate after merge; the whole post-merge tree is not claimed to have been rerun. The earlier 12 fixture failures were absent. See https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1305#issuecomment-7359228528.

This evidence/test-only candidate starts at 3cf38d7545acc6c3e6aac4c86aa75f720ba425ee. The current music.py blob f82e7d5d9faf0e66f1ce9e7a856697d7cdcb9ad9 includes the integrated actual SMF clock. New test test_res05_wire_matrix.py writes/parses 175 actual SMF headers, then checks 10 origins up to 7200.125 s for each rate/tempo pair and scoped checkpoint revisions. Selected-source harness (MIDI writer and clock functions matched to GitHub; controlled surrounding dependencies):
- old nominal-clock implementation: 99 failed, 76 passed;
- integrated actual-clock implementation: 175 passed in 1.98s.
- independent Fraction oracle: 175 period checks, 1750 origins (780 improved, 970 equal, 0 worse in MIDI phase), 1750 CLI unchanged checks, 1050 revision checks; maximum remaining candidate phase 0.400006 MIDI tick. This is not a claim about PCM or listening equivalence.

Native selected-source, offline FluidSynth 2.4.4 / FFmpeg 7.1.5 / TimGM6mb 1.3-5: two 1200.125 s, 8000 Hz mono PCM16 streams, strings, 4/4, 38 chunks each, 9601000 frames and 19202044 WAV bytes each.
| BPM | elapsed s | LUFS | true peak dBTP | PCM SHA-256 |
| --- | --- | --- | --- | --- |
| 30 | 8.733 | -54.3 | -39.0 | 1d1c31307058ed3a54df5a1b8d8ff4afbea56f0e633d8191dbe671ce35fafeaf |
| 30.125 | 8.854 | -54.3 | -39.8 | 819c7e36ac8fec2024aad3acbcc38931a7c1e214f0e63d20b13ee4a6ba17ae4b |

Peak child RSS 33780 KiB; parent RSS 125348 KiB. No clipping. Each chunk was appended and released before the next, without retaining full PCM in RAM; temporary outputs removed. Kernel-denied network access. The 24 kHz/123.51 BPM 20-minute attempt did not finish in the allowed execution window (at least 126 completed chunks): NOT_RUN to completion. The native harness is not full render_music acceptance, a reference-comparison test, or a mastered release. The prior 8 kHz piano whole RMS difference remains disclosed (approximately 0.233 to 0.240 PCM16 LSB RMS); no listening or universal continuity claim.

Local dependency inventory: libfluidsynth3 2.4.4+dfsg-1+deb13u1 (Debian copyright LGPL-2.1+ overall); TimGM6mb package 1.3-5 (SoundFont GPL-2, independent output/distribution rights review still required). The exact local library SHA-256 d1842aa8e4a303f054ae1740414839ed2881484c81ce5e78e4ef6f648278fca5; SoundFont c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854; FFmpeg e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a. No binaries, samples or models added to repository. No verified local ACE-Step/AudioCraft installation (packages absent in current environment); actual inference NOT_RUN. Native Windows FluidSynth, NVDA, listening, final packaging and distribution clearance NOT_RUN.

Run the new test from carr-library with `python -B -m pytest -q --import-mode=importlib tests/audio/test_res05_wire_matrix.py`. The updated exact-source workflow includes it on both operating systems. New full CI acceptance remains pending.

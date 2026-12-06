# RES-02 — Unicode speech boundary receiving, 2026-12-07

Source fix: DONE (PR [2840](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2840), integrated f8a1d63a95be11f198a2c4411f4c6dc8c5c33c6d). Donor #2828 closed as received, not separately merged.

- Baseline with tests only: 61c62b9c922be17d59b003b2d68c12d183f4c0f7; [run 47709237732](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47709237732), job 146270793614: 331 PASS, 25 FAIL in speech normalization; no skips.
- Qualified donor: 153ebae567af1cec9b3328b1f500c4c3f9bc5976; [run 47709094730](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47709094730), job 146270336754: 5187 PASS across 91 unique modules (deduplicated by module; repeated counts agree), 0 failed/skipped. Speech normalization 356 PASS, including 28 new cases. One warning reported in one suite.
- Native source checks: reading 32, appearance 64, speech preparation 48. SAPI5 Microsoft David Desktop en-US, 59988 frames at 24000 Hz, PCM SHA-256 2666d162e40bad74034e0ac209579bfe1866a2095e4ea3e11276502776421f52. Flite source resume PASS. Physical playback/keyboard, NVDA and listening NOT_RUN.
- Two exact receiving blobs: src/carr_library/reader/speech_normalization.py 87b22a3237b88ec521ff712c1ad579410bde92dc; tests/reader/test_speech_normalization.py e268d5125bb1daebbdd0802a0553cec40a193478. Both verified at the integrated merge.
- Diagnostic branch adds this record only; source-only workflow must independently report its exact tested SHA. Postmerge runtime NOT_RUN at creation; SAPI4 real installed voice and manual acceptance remain open. No application compilation or installation requested.

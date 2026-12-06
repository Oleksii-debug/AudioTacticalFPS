# Durable actual Windows source success packet

The deterministic archive res02-8ad6-success-originals.tar.gz contains the 10 unchanged packet files described below. Archive size: 137223 bytes. SHA-256: 1aef44b656673fdec12e0c94d74243f6dc8e7fc4f0abca5621dce5fffcaa9af6.

evidence-manifest.json records every member size, SHA-256 and Git blob ID. archive-receipt.json records deterministic construction and the inspection for accidental transport credentials. No signed download response or URL is included.

This adds four evidence-only files to the inactive evidence branch. Its runtime remains historical f921; all earlier archives and evidence remain unchanged. Actual current-source execution is bound to 8ad6 below.

## Current RES02 Windows source closure

The actual existing RES02 workflow succeeded on source `8ad6aaa133e2c3659032ac4ddb28f17471a8119f` and product tree `9f82a4109020aafb6b5d54dc7a8eee4726b2e5de`.

- Run: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47587810347
- Attempt: 1; job: 145886883922; Windows Server 2022; Python 3.11.9.
- Actual execution: 2026-12-06 00:30:44–00:40:57 UTC.
- Primary run and job conclusion: SUCCESS; every recorded step succeeded.

## Exact fixture result

Both integrity and reader originals contain the same ordered 1,403 IDs from `tests/citations/test_res10_attestation_cancellation.py` as the retained qualified baseline and corrected execution. All 1,403 now pass in each cohort, including all 256 original shifted-offset cases. The two cohort executions are not counted as separate unique tests. The qualified one-keyword fixture blob `05080ec153b7458ad17c659a51556246d72b09f5` was received through PR #2545; production code and assertions stayed unchanged. Historical Windows failures remain retained as failures in the earlier evidence.

| Original cohort | Modules | Passed cases | Fail/error/skip/xfail/xpass |
|---|---:|---:|---:|
| Integrity | 16 | 2,593 | 0 |
| Reader | 56 | 3,149 | 0 |
| Paced reading | 23 | 1,706 | 0 |
| Playback | 2 | 11 | 0 |
| Real Flite resume | 1 | 1 | 0 |

Cohort populations overlap; this table is not a unique aggregate count. Native source originals additionally record 35 live-reader/SAPI checks, 64 appearance checks and 48 speech-preparation checks. The live-reader record contains actual SAPI-generated PCM and controlled PCM hashes.

## Retained original evidence

Exactly one artifact was downloaded: ID `15961797641`, `original-evidence.zip`, 118,973 bytes, SHA-256 `75016baebb1f5945bc5ee38f66201192e2200592f2207d3e58c2e8d883a6dea6`. It matches GitHub's declared digest, has 22 members, passes CRC inspection, and all 21 declared member hashes match the untouched original bytes. The signed transport URL is excluded from the download receipt.

The primary run, attempt-job and artifact metadata are retained in the three `*-original.json` files. `member-manifest.json` records every original member. `ordered-1403-ids.json` records the reconciled IDs, SHA-256 `46b95acc9b40e9f447ac4db141741b317feb7626e8134fb6d21d2cf94f172793`.

`success-review.json` SHA-256: `dc630e945e6770b8d033f819f09b96a64038bd69a535e1e4b356c2271a53cacb`. It binds the actual source, primary outcome, original hashes, module summaries, native records, accepted receiving proof and the original baseline/fixed identity. All 30 declared runtime-input hashes match the inherited source bytes; the accepted 8ad6 delta changes only three test fixtures.

This is actual Windows **source** qualification. Application installation, release build, physical playback/keyboard, NVDA and neural inference remain `NOT_RUN` in this artifact. Their existing product acceptance routes remain separate. This review performed no tests, source edits, workflow activation, cancellation or additional artifact capture.

# Current-owner manual OCR rotation receiving evidence

## Executed revisions and separate results

| Revision | Exact tree | Actual execution |
|---|---|---|
| Public manual OCR receiver `80d66d8034a9acc95fd06056c8b3e67091757a6e` | `eabd07316dc9b54c4d22dab0885a6dd416120282` | Nine complete source modules: **547 PASS** (519 contracts and 28 actual Tesseract cases), zero adverse outcomes. Separate bulk-policy module: **28 PASS + 45 subtests**, zero adverse outcomes. |
| Current-owner merge `0632d264124d44fd30abaa75d4a0199f55dcf614` | `4b7d48bea184460eaa57416a0d8ca9e582e17de0` | Four complete actual OCR modules: **28 PASS** (6 automatic, 16 manual native, 4 conversion, 2 restore), zero adverse outcomes. Separate bulk-policy module: **28 PASS + 45 subtests**, zero adverse outcomes. |

These populations overlap and are not added into a combined acceptance total. The second execution specifically replays the routes affected by the newer backup settlement and automatic OCR source-identity guards. The 519 unchanged contract cases are retained as the exact earlier public-source result.

The tested merge has ordered parents `80d66d8034a9acc95fd06056c8b3e67091757a6e` and `a8fe5cc495925b52521b2b2e8ae4ebbd31cc78ab`. Its source is now an immutable public Git object. The current native process completed in 27.92084 seconds, and its bulk-policy process in 3.535616 seconds. Both exited 0. Git identity and tracked-clean state were checked before and after each packet's execution. No workflow or owner branch was activated for these executions.

## Exact installed population reconciliation

The unchanged original bulk population was A=7094, B=121, total 7215. The accepted manual dialog adds 7 cases to worker A. The fresh owner adds 3 subtitle cases, 4 subtitle-editor cases and 2 streamed-import CLI cases to existing worker-A modules. Thus the exact expected population is **A=7110, B=121, total7231**.

This receiving changes only the two expected-count constants, from A=7101/total7222 in the already-merged manual receiver to A=7110/total7231. Worker B, selector inventories, hashes, deadlines, complete-collection enforcement and rejection of failures/skips remain unchanged. The two-line diff is retained in `bulk-count-reconciliation.patch`. Both independent inventory reviews are included verbatim; the newer review covers the frozen owner `a8fe5cc495925b52521b2b2e8ae4ebbd31cc78ab`.

The policy-module result exercises the enforcement harness. It does **not** claim that the full 7231-case installed Windows population has executed. Actual installed Windows bundle, native wx/NVDA and final owner qualification remain **NOT_RUN by this packet**.

## Preservation and evidence continuity

`merge-preservation.json` records that all 49 accepted non-counter postimages and all 64 newer owner postimages are exact. The accepted 50-path scope and fresh 64-path scope have zero overlap. Newer workflow queue metadata in the live owner must be retained by the narrow receiving; the deliverable consists only of the counter change and this evidence directory.

The previous private `/tmp` checkout and original owner logs were lost during a host reset. They have **not** been reconstructed, substituted or relabelled. The two directories below hold newly captured original stdout/stderr, with their own exact commit/tree, actual environment, commands, timestamps, process exits and SHA256 hashes:

- `public-80d66d8/`: fresh nine-module public-source replay after the reset, captured from 2026-12-05T21:43:22.670447+00:00 to 2026-12-05T21:44:00.402853+00:00.
- `current-0632d264/`: fresh affected-route replay after the final merge, captured from 2026-12-05T21:54:26.109154+00:00 to 2026-12-05T21:54:57.567013+00:00.

Each original process log was written directly to the workspace during execution. Actual dependencies and English/Ukrainian/OSD pinned-model hashes are retained in each environment identity. `run_acceptance.py` is the executed recorder; `reproduce.sh` retains the exact commands and sends any later replay to separate `.rerun` files.

`SHA256SUMS.json` covers every packet file except itself. The sparse source checkout and temporary pytest/native data are not included in this packet.

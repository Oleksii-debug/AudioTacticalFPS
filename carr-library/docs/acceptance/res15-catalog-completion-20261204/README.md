# Resonance qualification evidence

This bundle preserves completed checks, original failures and later corrections with exact source identities. It is an intermediate evidence snapshot, not an overall product acceptance. **Frozen checkpoint for exact `bcb28e50`: 122 complete selected modules / 4662 unique passing testcase IDs in each Linux source and installed-wheel mode after separate complete-module recovery.** Both original complete runs remain FAIL with six capacity-related failures each. The original `f90bf30` journal identity defect and its correction are retained as separate evidence. This checkpoint does not qualify a later receiver composition.

## Completed component scopes

| Scope | Exact revision | Observed result |
| --- | --- | --- |
| Catalog boundary baseline | `4a5975d` | 6 PASS / 6 FAIL in the new 12-case boundary matrix |
| Initial catalog candidate | `0b2ac69` | 416 PASS in 16 complete modules after six historical status expectations were corrected; original 410 PASS / 6 FAIL retained |
| Catalog cursor correction | `2ec1eb8` | 422 PASS in the same 16 complete modules; zero failures/skips |
| Unchanged independent cursor probe | `0b2ac69` → `2ec1eb8` | 14 PASS / 4 FAIL → 18 PASS / 0 FAIL |
| PR 2129 search/citation selection | `d1fe7df` | 363 PASS in 19 complete modules |
| PR 2127 runner selection | `03d4cbd` | 9 testcases PASS; 6 subtests reported separately |
| Previous combined source selection | `6eb7827` | 77 unique modules / 2923 distinct cases PASS; zero failures/skips |

The 60-case focused catalog run is a subset of 422. The previous 175-case audio route selection is already included in 2923. The cursor probe retains the primary exception and its diagnostic context; explicit cursor/generator closure resolved the four failures. The separate six-case context-clearing experiment is causal diagnosis only. PR 2129's later `9982a32` delta added two CI selectors while preserving the complete product/tests/scripts subtree; its delta review is separate from execution.

## First composition and fixture correction

Published PR 2140 head `f90bf30a7798121249df04002bf570bb34155e5c` and executed local source `7992e7c0708ebab07d75e0e0885027706fee92ca` have independently verified identical Git tree `c1ab1dab998bfb21aac395507209f51b3b933785`. Their product source tree is `520a01a9a9be3297e2337c57641b844f8c125851`. Wheel build/install exit evidence and wheel identity are retained without including the binary wheel.

- Source attempt 1: **122 complete selected modules / 4626 PASS**, zero failures/skips; both group exit codes zero.
- Installed attempt 1: **121 modules passed / 4589 testcase PASS**, plus **one collection error** in `tests/search/test_res11_gold_metadata_binding.py` caused by the sibling `_res11_source_fixture` import. Offline exit code 1; numeric-loopback exit code 0. This original run remains **FAIL**.
- Test-only correction `f3b4f9e672cdde4543f71ea9d9b38e2b60c2c522`: **37 source PASS and 37 installed PASS** in that complete test module, zero failures/skips and zero runner exit codes. The installed runner matched all **475 declared Python files** to source. Product tree, fixture bytes and existing check/test function ASTs are unchanged. The exact one-file delta, manifests and raw logs are under `fixture-correction/`.
- Reconciled component coverage contains **122 unique modules / 4626 installed testcase IDs**, by combining the 121 passing initial modules with the corrected 37-case module. This is bounded component coverage, not an unexecuted new complete run.

`final-attempt1/final-environment.json` records actual interpreter/dependency details and reconstructed reproduction commands. Original stdout, exact selection and terminal group exit codes remain separate evidence. Historical raw manifests retain their original wording and statuses; later fixture-correction fields and this README explain their chronology.

## Windows source job on f90

Original GitHub Actions run **47426631033**, attempt 1, job **145368748793** completed successfully on Windows/Python 3.11.9. Its original full job log and parsed source summary are in `windows-f90/`. An independent recount of the raw log found **26 unique complete module receipts / 791 PASS**, zero failures/skips and all pytest exits zero: 10 existing source modules / 369 cases plus 16 catalog modules / 422 cases. The 422 overlaps the catalog scope; it is not an extra unique-case total.

This proves that exact Windows source job on `f90bf30`. It does not prove a Windows installed wheel, installer, native NVDA/UIA/MSAA interaction or the entire workflow. Other job states in the preserved review are observations at the recorded time, not live status.

## Journal identity finding and narrow correction

Independent saved probe `journal-identity/original/probe-2140-journal-identity.py` performed real SQLite catalog COMMIT followed by the original EIO, then changed the journal edition immediately before reconciliation. On exact `f90bf30`, **all three routes incorrectly received complete** while the immutable catalog still named the original edition. The primary error, source bytes and checkpoints were preserved. `probe-2140-journal-identity-f90.json` and `review-2140.json` retain the original **OPEN_AT_F90 / FINDING_FALSE_COMPLETION** evidence.

The existing source/installed/Windows PASS counts remain valid bounded observations. They do not establish that this additional defect is absent. The four-line guard in exact `e56ea91c51ac3e0f5729a4d63e82880a62679df3` rereads the current journal identity inside the existing reconciliation transaction. The identical saved independent probe now passes all **3 routes** with pending state, original EIO, settled transactions and unchanged catalog/source/checkpoints. The fixed report, updated review and exact delta are under `journal-identity/fixed/`; the earlier OPEN review remains unchanged under `original/`. The focused result closes this narrow probe finding on the corrected bytes. The terminal component and complete source/installed attempts, including their separate capacity recovery, are recorded below. Original nonzero exit statuses remain unchanged.

## Corrected candidate: terminal results and reconciled coverage

Published head `bcb28e50c0f4918a28481c9d70bb4fb60ac6fb5c` has the same independently checked tree as reviewed local `e56ea91c`: `97d7d9ed05a812e01c2ba3ace6ab525ec7d9713b`; product source tree `d2529e539c9c9015eede323b56cf6c79e79e1ac0`. The rebuilt wheel is 2,769,317 bytes, SHA-256 `d187a3df91e454f952f799bb4f0629855868ad1bcf7b42b3e0bdadcaa9d2d66a`; build and installation exited zero. Original commands, logs, terminal exits and clean checkout identities before/after are retained.

| Scope | Original complete attempt | Separate complete-module recovery | Reconciled passing-module coverage |
| --- | --- | --- | --- |
| Corrected component source | 17 modules: 485 PASS / 10 FAIL; exit 1 | 3 modules: 75 PASS; exit 0 | 17 unique modules / 495 unique PASS |
| bcb source | 122 modules: 4656 PASS / 6 FAIL; offline exit 1, loopback exit 0 | 3 modules: 23 PASS; exit 0 | 122 unique modules / 4662 unique PASS |
| bcb isolated installed wheel | 122 modules: 4656 PASS / 6 FAIL; offline exit 1, loopback exit 0 | 3 modules: 23 PASS; exit 0 | 122 unique modules / 4662 unique PASS |

All rows have zero skipped cases. Each complete bcb mode initially has 119 passing whole modules and three failing modules. Recovery reran precisely the three whole modules: archive directory import, batch result binding and EPUB import. It repeats 17 already passing testcase IDs from the partly failed modules; those 17 are excluded from the final unique count. The selected complete-module coverage uses 119 passing initial modules plus three passing recovery modules. This is **reconciled passing-module coverage**, not a relabeled successful original run or an unexecuted new 122-module run.

The component recovery similarly replaces three initially failing whole modules and excludes 65 repeated prior passing cases. Its 495 cases are a subset of the bcb 4662. The 96-case focused catalog/terminal run is also a subset. The separate 36-case identity-field baseline failed all 36 new cases before the guard; its 36 deliberately deselected existing cases are recorded separately and are not a skipped qualification lane.

The independent recount verified every per-module receipt against individual PASS testcase rows, exact selected-module sets, no duplicate IDs, terminal execution log hashes and group exit codes. Source and installed modes contain **identical final testcase ID sets**. SHA-256 of sorted UTF-8 IDs with a terminating LF after every ID is `94fa2563a78ee1a979717b03fd798e4b20f55b94106470a85551c9af93d8716e`. Installed package identity matched all 475 declared Python files before each of 122 initial modules and three recovery modules. Modes and retries must not be added as distinct coverage.

`final-attempt2/reconciled-summary.json` contains the independent result. Run `python audit-bcb-receipts.py` from this bundle to verify all stored hashes and reproduce the recount using only the Python standard library.

## Capacity observation and preserved failures

The failing attempts encountered import resource admission while actual free space was below the unchanged reserve. The parent reported a rounded `df` observation of approximately **1.5 GB free** before recovery; no byte-precise pre-failure measurement is inferred. The unchanged admission requirement is **1,879,048,192 bytes (1.75 GiB)**: 1 GiB output, 512 MiB temporary workspace and a 256 MiB minimum reserve. `capacity-observation.json` records actual free space after capacity returned, including 4,888,797,184 bytes on `/tmp`. Recovery receipts separately record actual free bytes before their commands.

Capacity returned through another owner's or pytest cleanup. The parent did not delete other owners' temporary files. No product code, tests, quota or timeout was changed for capacity recovery. The recovery commands use one worker and retain the original failed logs, ten component failures and six failures per complete bcb mode.

## Selection metadata correction

The first preserved `final-attempt2/final-selection-attempt2.json` snapshot includes two unused stale local-build fields carried over from attempt 1. Its main bcb source/tree and selected groups were correct. The original bytes remain unchanged as historical evidence. `selection-corrected.json` removes exactly those two fields; `selection-metadata-correction.json` records both hashes and the reason. All selected groups, actual execution commands and wheel identities remain unchanged. The recount uses the corrected selection and original execution manifests.

## Later receiver composition is outside this checkpoint

The earlier integration review's comparison with receiver `16730bc7` is a dated historical observation. The actual receiver later advanced to `6d1c7db0b5a6e22eaec89899c130a6e947f26552`, including another catalog implementation and three real ingest conflicts. The dated updated review and read-only merge output are under `integration-current-context/`. They require a separate composition and qualification; bcb receipts do not certify its receiver changes.

The control ref `d9f58f50` has a reviewed trigger-only workflow delta and the same complete `carr-library` subtree as bcb. Its expected CI count and queued job observations are not completed execution evidence. The separately preserved Windows 791-case result belongs to f90 only.

## Integrity, counting and limits

`bundle-manifest.json` maps every copied original to its original path, raw byte count and SHA-256, stored file, stored byte count/SHA-256 and exact source binding. Compressed originals use deterministic gzip: empty filename, zero modification time, compression level 9. Decompression must reproduce the recorded raw bytes exactly. Original JSON manifests and probe code are copied byte-for-byte; generated files identify their provenance. All included bytes are rehashed after writing.

Do not add overlapping scopes, repeated modes, reruns or counts from different source revisions. The 122-module selection is bounded and does not claim that every repository test ran. Linux source and isolated Python wheel tests, and the separately identified Windows source job, do not establish native accessibility, physical audio-device behavior, human listening quality, actual model quality or final release readiness. Inputs are synthetic test fixtures. No user recordings, books, credentials, private model assets or runtime environments are included. Nothing in this local bundle has been published by its preparer.

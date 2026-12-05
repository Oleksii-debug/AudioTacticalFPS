# Import publication settlement — 2026-12-04

**DONE — source implementation and local qualification.** The final strict run passed **544 cases across 21 complete modules**, with zero failures or skips and exit code 0. Remote Windows/Linux CI and native release acceptance remain **NOT_RUN** in this record.

## Result

One settlement helper now reports a verified durable import as `complete` or `superseded`, including through the actual `LibraryApp` after late cancellation. It rechecks current journal identity/checkpoints, sealed source pages and catalog integrity before acknowledging success. Uncertain recovery preserves the original exception and actual durable receipt. Recovery neither republishes a durable source nor reactivates an older revision; deliberate replay still validates metadata and collection membership.

Streamed/PDF verification explicitly closes catalog cursors and checkpoint generators even while the original exception, context and traceback remain retained. Ordinary ingest also keeps its publication flag set through `storage.check()`, so a lost acknowledgement from that post-publication integrity transaction can be settled. Persisted corruption still fails closed.

## Preserved coverage and provenance

| Source | Cases | Retained coverage |
|---|---:|---|
| Root acknowledgement suite | 40 | Actual application success/replay, stale rehashed checkpoints, sealed-source corruption and receipt failures |
| PR #2136 at `e8352ccc370332d2e495bafe8f7424a7a209793f` | 45 | SQLite errors, independent superseding writer, malformed checkpoints and durable receipts |
| PR #2140 at `f90bf30a7798121249df04002bf570bb34155e5c` | 36 | Retained-exception readers, invalidated catalog owner and receipt failures |
| Independent PR #2139 comparison | 12 | Direct storage/actual publisher schemas 5/6; healthy and corrupt postcheck COMMIT boundaries |
| Adjacent import/storage modules | 411 | Original-source/checkpoint validation, replay, worker publication and transaction/savepoint ownership |

All original fault parameters and data-integrity/no-republication assertions are retained. Expected returns, unresolved journal states and diagnostic notes were reconciled explicitly to the stronger outcome contract. The five reader-lifetime methods match the #2140 donor AST; its six retained-reader test cases are byte-identical. The postcheck negative cases preserve the exact primary exception, zero indexed rows, nonterminal journal state and a fresh integrity-check failure.

Adoption of #2140 ends at **exactly `f90bf30`**. Later revisions of that PR are outside this acceptance. The independent #2139 comparison used `1575b509f59e7168103bd0dfe3fb82b709c5d31e`; its SaveAll work remains separate.

## Evidence

Validation used canonical base `d7fecbbf68d4857ca2956ec44414e25935139dd6` plus the reviewed source changes. The run completed in **137.07 seconds**. All **2,549** captured inputs were unchanged before/after, with scoped input digest `fbc686f1fcb61a0e04c8768236e26df17d2da40a4f770a3aec1d782d2df4ba5d`. The persisted 121,478-byte [primary log](strict-source.log) has SHA-256 `53b31e81f84289f77bf7ba1122ba124c332283291d1ef93a60f536e6d3f85ff8`.

Independent comparisons separated real defects from contract differences: the #2140 source reproduced four locked-database reopen failures, while eighteen other disagreements concerned success returns or notes. The postcheck comparison reproduced six healthy-publication failures; all six corruption controls stayed fail-closed. The #2136 comparison likewise distinguishes successful-result, journal-state and diagnostic differences rather than labeling every failed assertion a separate defect. Exact counts and source hashes are in [summary.json](summary.json).

An earlier 544-case **20-module import/installer** composition and a pre-lifetime 198-case run are historical evidence for their recorded bytes. They are different selections from the final 544-case import/storage run and are not added to it. Initial ENOSPC-truncated comparison logs and the interrupted twenty-module disk-reserve attempt are explicitly **NOT_ACCEPTED**.

## CI and acceptance boundary

[The focused workflow](../../../../.github/workflows/resonance-ingest-settlement.yml) preserves all sixteen catalog/recovery modules added at #2140's adopted commit, plus the distinct reconciliation/postcheck coverage. It runs only for pull requests to `resonance/cloud-handoff`, uses the exact PR head on Ubuntu 24.04 and Windows 2022, installs declared dependencies without installing the application, rejects skips/expected failures, and compares source hashes before and after. There is no duplicate push trigger.

Workflow execution, native installer, installed application, NVDA and external-model qualification are **NOT_RUN** here. This source-level DONE record does not close those release gates.

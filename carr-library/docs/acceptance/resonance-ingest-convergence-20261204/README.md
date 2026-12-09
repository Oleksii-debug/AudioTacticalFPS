# Import settlement convergence — 2026-12-04

**DONE — source convergence and complete local qualification: 749 PASS across all 27 complete modules, zero failures or skips, exit code 0.** The final run took 50.48 seconds. All 2,566 captured source, test and workflow inputs remained unchanged. Installed/native acceptance of this final composition remains separate.

## Final source and behavior

This composition preserves canonical `3ac6c43480c36b0e09c14b7eb2a7e0093f52d09a`, including its merged SaveAll and later recovery work. Four caller files remain byte-identical to PR #2164 at `f9acc81114c0b83fc007a6401d1ca2fa3184dcd8`; its single settlement helper gains the reviewed active-transaction guard correction. Only these five product paths differ from current canonical. There is no database-schema change or second settlement implementation.

Verified durable imports return `complete` or `superseded` through the actual application, including after late cancellation, without republishing source or reactivating an older revision. Recovery rechecks current journal identity, checkpoints, sealed source and catalog integrity. Streamed/PDF readers close even while the original exception remains retained, and ordinary ingest can recover a lost acknowledgement from its post-publication integrity-check COMMIT.

The final review exposed an additional timing defect: a foreign catalog transaction could start after durable publication and journal rollback but before settlement. Returning `None` at that guard caused the original failure handler to overwrite the pending receipt as failed. The corrected helper raises through its existing error-preserving handler, retaining the exact original exception, pending journal and foreign transaction. The three affected routes reproduced the defect; all eighteen faithful negative controls now pass.

## Complete coverage and primary proof

| Retained scope | Cases |
|---|---:|
| Actual application acknowledgement and replay | 40 |
| PR #2136 durable receipt regressions | 45 |
| PR #2140 readers and later current-identity cases | 72 |
| Independent integrity-COMMIT controls | 12 |
| Five canonical recovery/publisher/reader modules | 132 |
| Gold citation metadata and fixture loading | 37 |
| Adjacent import/storage ownership and replay modules | 411 |
| **Complete final gate** | **749** |

[The primary log](strict-source.log) is 161,071 bytes with SHA-256 `c0068f89efbd64b9fb22b5692160a3dfc4d37c55d3c0052a797bfc68c642c89f`. [The validation receipt](full-source-summary.json) records every complete module and its actual count. The [before manifest](source-before.json) equals the captured after manifest, with scoped digest `8f88598525601fc25c0f5b031db96e4cf11dfbe550a26588490f6c11bf24f4c3`; an independent review rehashed all 2,566 current inputs and confirmed the same bytes. The local checkout's underlying HEAD is `36077ec9`; its explicit canonical composition is `3ac6c434`, as recorded in the receipt. Publication commit identity is bound separately after commit creation.

All original test names, parameters, real SQLite fault classes, integrity checks, source/checkpoint assertions, reopen checks and no-republication checks are retained. The final corruption hook executes before the real settlement helper's transaction guard, after proving actual publication and journal rollback. Its six mutation bodies match canonical. The four explicit fixture loaders match current canonical, the retained-reader module matches canonical exactly, and the added #2140 identity test changes only the diagnostic literal required by the shared helper. [The independent review](canonical-review.json) and [summary.json](summary.json) record the exact hashes and boundaries.

The unchanged canonical tests initially produced 49 PASS / 83 FAIL against the restored outcome contract; those are not 83 independent defects. The intermediate 132-case adaptation passed but placed its fault hook too late, so it is **NOT_ACCEPTED for timing parity**. Its [log](canonical-132-initial-hook.log) is preserved. The faithful [pre-guard baseline](pre-guard-baseline.log) produced 15 PASS / 3 FAIL, followed by [18 PASS after repair](pre-guard-final.log). The corrected [132-case canonical run](canonical-132-final.log) and the complete 749-case gate use the final helper. These supplementary counts are not added together.

## Historical installed evidence

The earlier [544-case source receipt](../resonance-ingest-settlement-20261204/README.md) remains unchanged and is historical evidence for exact f9 bytes. The [fresh installed-wheel receipt](installed-f9/summary.json), [installed log](installed-f9/strict-installed.log), [wheel proof](installed-f9/source-wheel-proof.json) and two loaded-module audits establish **52 PASS on Linux for exact f9**, with all 476 required runtime files verified. The two test processes loaded 68 and 67 production modules from that installation.

The 2,770,637-byte wheel has SHA-256 `ea0bd2a18229d37ef9744302b859fc454bad5cd14b0f4d29450da8d87c924d95`; the binary is not stored in Git. These installed results precede the final helper correction and do not qualify the current composition or a Windows release.

## Active owner-package handoff

The existing successful owner producer `47425903167` and artifact `15892781255` belong to owner source `7065e4ac474e0ba95703395b7d198b9d3f6fa30d`. They are not acceptance of f9 or this final source. The active owner worker retains responsibility for the current package; this review started no duplicate native build.

[The bounded owner patch](owner-7065-port/owner-source.patch) contains the five f9 product files plus only existing `Storage.transaction`, `Storage.stage_revision` and `_close_stage_resource` prerequisites. Constructor, backup, migration, schema and other audio behavior remain owner-identical. [Its original receipt](owner-7065-port/summary.json) supplies exact preimages, resulting hashes, [52 source cases](owner-7065-port/strict-52.log) and the [test patch](owner-7065-port/owner-test.patch). The first missing-helper-argument probe was 12 PASS / 40 FAIL; an optional broader attempt interrupted by ENOSPC is **NOT_ACCEPTED**.

Apply the [incremental guard patch](owner-7065-port/guard-followup/owner-settlement-guard.patch) after that bounded patch. [The guard follow-up receipt](owner-7065-port/guard-followup/summary.json) records the same three owner-route checks failing before repair and passing after it; the other six product files are unchanged. The historical 52-case result is not relabeled as a rerun of final owner bytes.

Verify current preimages before adopting either patch into the active owner union. Include and hash the new `publication_settlement.py` in the rebuilt wheel and regenerate its actual installed inventory; repository Python-path counts are not an installed-file count. Use the existing exact-source installed/native producer and preserve its accepted lineage.

## Remaining release boundary

The focused workflow preserves **27 whole modules** on Ubuntu 24.04 and Windows 2022, checks out the exact PR head, rejects skips and expected failures, hashes source and fixture inputs before/after, and has no duplicate push trigger. This record accepts the complete **local source** run. Hosted execution, a fresh installed wheel and native Windows/NVDA acceptance of the final composition are **NOT_RUN here**. The earlier f9 hosted run `47431055015` was still queued at the last observation.

# Canonical recovery and Save All port

This packet applies only to canonical D `01691ea24ea919b76aff8083a7fa489ac06ec506` / tree `95f9d2495bf7be839a805df9704dc2be660519aa`. The source-only proposal is `8a6155a293314ffd480f08f14c270e7e2432d6ee` (4,585 leaves). No commit, ref, workflow, or model run was created by this packet.

## Actual result

The exact two donor modules on unchanged D produced **42 failed / 8 passed / 0 skipped**: acknowledgement 34 failed / 6 passed, cross-draft reentry 8 failed / 2 passed. The candidate passed **567 cases in 28 complete modules**, with no failures or skips, using the unchanged strict offline runner and CPython 3.11.18. All original 50 case IDs are retained and pass on the candidate.

The 112 added regression cases cover actual catalog acknowledgement faults, terminal receipts, SQLite rollback ownership, retained verifier readers and cross-draft callbacks. The remaining 455 cases belong to 22 unchanged canonical modules. No existing canonical assertion or selector was changed.

## Narrow source scope

Seven runtime paths contain six modifications and one new settlement module. The five ingestion/application paths reuse the reviewed PR2164 implementation after full comparison with D; Save All uses the bounded PR2139/2150 correction. The existing audio resource closer changes only its optional declared cleanup-exception argument, which the SQLite journal requires. Default callers retain their OSError behavior.

Six regression modules are added. Five are byte-identical donor files; the retained-reader module changes only a sibling import to the qualified `tests.ingest` path for importlib compatibility. Every test body, parameter and assertion remains exact.

All schema/storage files, 1,601 existing test files, 22 bootstrap entries, 134 packaging entries and the other 522 materialized source entries remain exact. The complete 32-hunk patch was actually applied and reversed against exact preimages.

## Packaging boundary

The unchanged source-wheel inventory admits this one new module automatically: the isolated port changes 474 required Python files to 475. Capture and lifecycle add their own modules in the future composition, so its final count must be recomputed from that complete source. This packet contains no wheel build, installed/native Windows acceptance, model execution, or promotion of older owner receipts.

See `source-acceptance.json` for exact identities, `actual-results.json` for all case IDs and module totals, `source-correspondence.json` for preserved definitions and bytes, and the two original logs for the failing baseline and passing candidate.

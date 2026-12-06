# Managed migration deadline: source qualification originals

This evidence-only checkpoint preserves the exact original 31-member archive for the two-file source receiver `208d7421bdd6f17c91cf869b9dc4bd4908608c48`. The receiver is a sole child of `8ad6aaa133e2c3659032ac4ddb28f17471a8119f`; its tree is `aa27c80e8df3654bbfe4af2867756f54a288c74b`.

## Exact original archive

- File: `managed-deadline-source-originals.tar.gz`
- Bytes: **77,481**
- SHA-256: `f8ed355bb9fdf0c0e3f1cc0b9998be72b015434297be2008c7040fb6b85ef7f7`
- Git blob: `cb2cdb22dcdc24f50c904a8394bf467b325f6bc3`
- Members: **31**; archive bytes were preserved without rebuilding or repacking.

`originals-manifest.json` records the original member identities. `receiver-manifest.json` binds the qualified source postimages, exact receiver, original native failure and qualification limits. Both files are also retained inside the original archive.

## Actual source qualification

The same complete 24-case module, `tests/packaging/test_academic_migration_native_policy.py`, produced **8 PASS / 16 FAIL** on the exact original helper and **24 PASS / 0 FAIL / 0 ERROR / 0 SKIP** on the published correction. Five baseline failures exercise actual deadline/finalization statements; the other eleven reflect the new batching API being absent from the old helper and are not eleven separate product defects.

All six original executions remain in the archive: both initial collection failures caused by an omitted sparse-checkout bootstrap directory; the baseline and fixed attempt exposing a boundary-fixture local-variable error; and the final baseline/fixed executions after that fixture correction. Logs, JUnit files, receipts, source snapshots, exact diff and primary GitHub readbacks are retained without rewriting failures as passes.

The correction preserves all 15 native migration criteria, final identity checks, protected-fixture cleanup and the aggregate 660-second deadline. It refuses late PASS after finalization and batches fresh, identity-verified Git object reads inside the unchanged complete wheel verifier. Actual native Windows completion of all 15 criteria within 660 seconds remains **NOT_RUN** in this source-only packet. No performance gain or native qualification is inferred from the source tests.

## Scope

This checkpoint adds only these four documentation/evidence files. All receiver source leaves remain unchanged. The evidence branch is `evidence/b0db-managed-deadline-source-20261206`; it is excluded by all 70 push definitions in the source's 93 workflow files. No product or owner ref, PR, workflow dispatch, collector, binder or native qualification is part of this publication.

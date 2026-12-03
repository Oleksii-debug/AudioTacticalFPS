# RES-11 integrated source qualification, 3 December 2026

These are synthetic Linux source-test receipts for the exact local merge of
2864d439969b155c5ee1089ebbcfa60e4bfdda4f and
e5f2ef4d2e4afc501a0e1905b7aa92cb41eda96f.

The tested commit was 4d5ccbc0c6cdd466478c7060e672a3a2b48dca49, full tree
ecda14d67d374b226a864043d8dc704e3ec622fa, production source tree
1657a1e130f40d50abe309b55aa37e6631d96ce1. It was a local, unpublished merge;
GitHub's then-stale pull-request merge reference was not substituted for it.
The publication branch contains evidence only and does not move the feature head.

## Actual result and interruption

All 148 required modules have complete, unique strict verdicts: 4,103 PASS,
0 FAIL, 0 SKIP, no missing or unexpected modules.

This was completed across two executions on one immutable source tree.
The first driver stopped with ENOSPC while copying output to the evidence
volume, after 124 complete modules and 3,390 passing cases. Its overall
return code is 1 and is retained as INTERRUPTED_ENOSPC. No unfinished module
is counted from that attempt. The 24 uncompleted modules were then rerun in
full: return code 0, 713 PASS, 0 FAIL/SKIP. This is not a single green
148-module process. Source and every required test-file hash were rechecked
after the recovery run and remained unchanged.

The test temporary volume retained its normal capacity reserves. Storage
admission, cancellation and integrity checks were not weakened. The genuine
restore fixture repair from PR #1439 is present as blob
16ec7dbd0c5698b3fc0f4dafd2e2c394db1c391e.

## Files and reproduction

qualification-summary.json maps every required module to its complete verdict.
invocation.json contains the actual argument arrays, working directories,
explicit environment and recovery instructions. dependencies.json records
the read-only CPython 3.12.16 interpreter and installed distribution inventory.
integration-identity.json and post-run-identity.json identify the tested tree.
Both compressed logs preserve the original output bytes; their uncompressed
hashes are in the verdict receipts. publication-manifest.json hashes the
published evidence files.

local-merge-objects.pack preserves the Git objects unique to the local merge.
In an isolated clone with both parent commits available, ingest the pack with
git index-pack --stdin, then inspect/check out the exact tested commit above.
The ordered module inventories and exact commands are included, so no test
selection depends on this chat.

These receipts do not establish Windows execution, spoken or manual NVDA,
native Office/Zotero, model quality, an installed application or a full-platform
release. Newer handoff changes require their own bounded integration evidence.
PR #1401 retains its independent exact-head Windows acceptance gate.

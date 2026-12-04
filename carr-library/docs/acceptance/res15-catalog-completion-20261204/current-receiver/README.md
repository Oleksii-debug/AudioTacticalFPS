# Final receiver source and installed proof

**DONE for the selected scope: 23 complete modules / 672 unique tests PASS in source and 23 complete modules / 672 unique tests PASS in the isolated installed wheel, with zero failures or skips.** These are two actual complete runs on exact local `f4086761ae9f5ec8dd8e1cc937249f3943385a65`, published as `1363d429003e832955ade76a5bf0906cb044c1ef`. Their full Git tree is identical: `6c16648bd573638de864092f0699884be058a214`.

## Exact source and wheel

The accepted receiver `2b8dc376`, first candidate `dc0ad6ea`, successor `f4086761` and published `1363d429` all have the same production subtree: `4f027ee409d9f3eaa0a4ece5acc940772c7e4b31`. The followup adds regression coverage, isolated fixture imports and one existing workflow selector; it introduces no new production implementation. `source-identities.json` records exact Git objects and parents.

The wheel was built from dc0 and remains valid for f408 because production bytes did not change. It is 2,776,924 bytes, SHA-256 `e3b80a50d5a8a9fb95415bb5333ef9abfdcb2ffdbbd34b9ceb285efa076cf4ce`; build and installation exited zero. Every one of the final 23 installed modules independently matched **476 declared Python files** to source. Actual commands, environment overrides, terminal receipts and raw logs are retained; the binary wheel is omitted.

## Preserved attempts

| Phase | Observed result |
| --- | --- |
| Original donor 72-case catalog regression on receiver production | 24 PASS / 48 FAIL at two old diagnostic-text expectations; original log retained |
| dc0 complete source run | 23 modules / 672 PASS / zero failures or skips; exit 0 |
| dc0 complete installed attempt | 19 passing modules / 582 PASS, plus four collection errors; exit 1, retained as FAIL |
| f408 complete source run | 23 modules / 672 PASS / zero failures or skips; exit 0 |
| f408 complete installed run | 23 modules / 672 PASS / zero failures or skips; exit 0 |

The four installed collection errors were bare sibling fixture imports. The successor changes those imports; independent review confirms 10 top-level definitions and 93 assertions unchanged. Both final modes reran all 23 modules. The original failed installed attempt is not relabeled.

The three successful 672-case runs have identical testcase ID sets, with no duplicate IDs. SHA-256 of sorted UTF-8 IDs, each followed by LF, is `d42d5e29baad7aee46a501ae2770c8c9ba29045e0a01f99685bc6b832fe9f8e7`. Repeated modes, revisions and independent probes are not additive coverage. `recount-summary.json` was independently checked against individual PASS rows, strict per-module receipts, exact module selections and terminal log hashes.

## Independent probes and diagnostic adaptations

The original three-route identity probe exits 1 because it expects the former diagnostic wording. All three raw route records show pending state, preserved original error and **no false completion**. Its retained aggregate label `FINDING_FALSE_COMPLETION` is a coarse legacy status contradicted by those route data; it is not treated as a new product defect.

The original eighteen-case adversarial probe has **6 PASS / 12 FAIL**, all at the old-note assertion. Separate copies of each probe replace exactly one expected note literal with the receiver wording. Byte comparison confirms every other probe byte unchanged. These diagnostic-compatible copies then pass **3/3 routes and 18/18 cases**. They are adapted-probe PASS results, not unchanged-original PASS. Original and adapted code, results, full logs, JUnit XML and exact adaptation diffs are retained.

An earlier eighteen-case output attempt hit ENOSPC, and one source preflight could not launch. Their incomplete original files are preserved under `aborted-output/`; they are not valid testcase or product-failure receipts. The complete later results remain separate.

## Merge and scope

PR 2140 subsequently merged as `e9b3ecae2550a03f72a95bc314f5c512e6d50c80`. The parent's original `integration/merge-verification.json` records the seven test/workflow paths, unchanged production relative to the then-current receiver parent, and preserved receiver ancestry. This is structural merge evidence. The 672-case executions remain pinned to f408/1363; no additional runtime result is inferred for later receiver changes.

This folder is a separate append to published evidence commit `7f566d8fc574dc713d80c8688183490694d91495`. The frozen 90-file bcb bundle remains unchanged. Its earlier larger selection is not transferred to this new production tree.

No completed current Windows source/installed or native accessibility receipt is included; the independent review recorded those CI jobs queued at its observation time. No installer, NVDA/UIA/MSAA, physical-device, actual-model-quality or whole-product release claim follows from these selected Linux tests.

## Integrity

`manifest.json` maps every preserved original to its original path, raw byte count/SHA-256, stored byte count/SHA-256 and exact source scope. Logs and JUnit use deterministic gzip: empty filename, mtime zero, compression level 9. Original JSON, source and patches are byte-preserved. The already compressed duplicate reviewer copies are omitted because their complete raw originals are included. Every stored file and decompressed original was rehashed before freezing. Inputs are synthetic test fixtures; no user documents, credentials, model assets, wheel binary or environment is included.

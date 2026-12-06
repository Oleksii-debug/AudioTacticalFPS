# RES08 current-source receiving: original evidence

This archive preserves the completed six-module comparison for source-only PR #2569 and the separately prepared, inactive existing-workflow selector postimage. It is an evidence-only commit; no source/owner reference is advanced and no workflow is activated by this publication.

## Exact identities

- Source commit: `7d26a23affaaed8af410dc405a13c43636070462`, sole parent `8ad6aaa133e2c3659032ac4ddb28f17471a8119f`.
- Exact tested source root tree: `ac20a5a7036267f107a24676852e533c3379c22d`.
- `carr-library` product subtree: `2f6c5a56614821de99a88ccb54c8af9f39dd0144`.
- Raw seven-file packet manifest SHA256: `43d07f3dab7dbca0d348be226dd26207b8d5a6d4552c42e1adff54dc5e86547e`.
- Unchanged strict runner: `31dc0af937c946d2cca84ba129e4897b1713968d`.
- Local original acceptance SHA256: `7fd1e4b01fce5080659e1866928121617fc7713ea9f78feb91812e37a3e71d85`.

## Actual results and their scope

The baseline uses the exact current8ad6 RUNTIME with the SAME FOUR received test postimages, including the two new metadata modules. It is not the unmodified8ad6 test tree. Its strict execution completed all six modules:124PASS/41FAIL/0ERROR/SKIP, exit1. Three queue-navigation and three prepared-PCM admission/publication failures are retained. The35 metadata cases fail because the old probe API lacks `expected_preset`; these failures do not prove that the encoder spontaneously loses tags.

The fixed execution uses all seven postimages and completed the same165 ordered unique IDs:165PASS/0FAIL/ERROR/SKIP, exit0. Both runs use Linux CPython3.12.16 and actual FFmpeg/FFprobe7.1.5. The six complete modules are test_player.py(37), test_playback_processing.py(34), test_res08_output_metadata.py(25), test_res08_output_metadata_real.py(10), test_media_conversion.py(38), and test_res08_stream_evidence.py(21). Counts in parentheses are actual fixed testcase counts, not extra cases to add again.

Each run has6132 complete input records (6130 original source leaves plus2 new test files), identical before/after. Only three runtime files differ between baseline and fixed. All original tests/helpers, the current CPU clamp and both CPU-policy cases are preserved. The POSIX same-size rewrite case remains a conditional definition under `if os.name != 'nt'`; on Windows it is absent from collection, not a skipped case.

All twelve original JUnit XML files, stdout/stderr, before/after input maps, execution/environment/runtime receipts, actual original preimages/postimages, strict-driver bytes, exact source publication/readback and independent review are included. An external read-only descriptor retained each XML inode through normal strict-driver cleanup. The first outer summary used an overly broad classname prefix for metadata_real; exact-name postprocessing of the SAME original XML corrected the labels without repeating execution. The original helper and preliminary receipt are retained. No test, driver, budget or skip was changed for that correction.

Independent review accepted the source preservation, original results and maps without executing another test run. These results are Linux source qualification; they do not claim current native Windows, installed-wheel, physical-device, NVDA, model-quality or final-package acceptance. Donor Windows evidence retains its original source identity.

## Inactive control for the same combined handoff

The separately prepared control commit is `e0f494e94ca1b1743c955d573460e9226cb1a608`, sole parent7d26a23, root tree `6476ac5a2b6f10ec7052aee3b8ea7399f91f494e`. Its product subtree is unchanged. Only `.github/workflows/res08-source-qualification.yml` changes, old blob2f6e5b2f to `a52d17e3379f5d61d5bd68dad9d22a2df53db2d9`.

Exactly two command lines change: both new metadata modules are appended once to Windows, and five missing receiving modules are appended once to the Linux command that already includes stream_evidence. Existing selectors, native controls/focus/conversion/stereo, ENOSPC, dependencies, timeouts, strict runner and triggers are unchanged. Original workflows, proposal, exact diff, primary remote readbacks and independent acceptance are included.

No activation branch or intermediate native run was created. Primary readback reported zero Actions for this inactive control. The final source branch `resonance/unified-product-final-20261205` does not match the unchanged RES08 push patterns; merely receiving this workflow does not execute it. Coordination and final-source/owner composition remain with root/B0DB. Related coordination: #2227 comments7449269559,7449338068,7449400978 and7449435264.

## Archive use

`archive-manifest.json` records decoded/encoded hashes, sizes and the complete member manifest. Decode `original-evidence.zip.base64` as base64 to obtain the original evidence ZIP. Every ZIP member was read back and checked against its byte count and SHA256; all CRC checks passed. The archived evidence files retain their original bytes.

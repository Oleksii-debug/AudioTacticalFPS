# Retain the complete original inventory before bounded transport

## Observed defect

Actual current-product native attempt 47334795196/1 at 3208f8a8cac6c6df9769d0c727114eba24b879d5 failed ordinary owned cleanup. Its first failure remains unchanged. The original final.json additionally reports: Complete original current-product primary retention: ValueError('A complete primary evidence frame exceeds its bound.'). Its original_evidence key is absent.

The exact authenticated original proof is fd3a434cc639039713ecd69ea91a72b367a5e8f3 / tree e96fd88e14335980374f4cbc82efe47e7ecae321, under carr-library/docs/evidence/current-product-loaded-driver-discriminator-20261204/native-47334795196/. The 83,586-byte diagnostic-originals-proof.json is blob275016802a89800df5f9b920b628e49455b11739, SHA-256 ff9dafd7d5a898ceb2c5e78a2742c2a0ff7910f1400bcbcba17625ced83f50d8. It preserves all 107 authentic files, all 1,172 chunks and 6,844,835 bytes, plus the explicit one absent allowlisted path. The archive-presence reconstruction is expressly diagnostic only; no producer inventory was fabricated and native acceptance remains false.

The exact old producer builds the complete inventory, emits it in one frame, then returns it to main for record["original_evidence"] assignment. Its aggregate ASCII frame reconstructs to 16,999 bytes, SHA-256 b0faa8fe876b2f81836ddfffb4bcc0e79380493de9f3b154beb32102f327bfcb: 615 bytes over the unchanged 16,384-byte cap. Root independently reconstructed the same result. The frame failure therefore occurs before the final assignment.

## Narrow correction

Candidate cc5d7d83a81b60a84ea9a01b1692cbd00f0c729f, tree f0539031c3cee396364fdd2f518020c7bc9ff5bf, is a five-leaf child of the actual native head 3208f8a8cac6c6df9769d0c727114eba24b879d5.

The complete inventory is assigned to the final record only after every original has been scanned within its existing fixed path, individual size, canonical single-link reader and 64 MiB total bounds. This assignment occurs before any output. An incomplete scan never publishes a partial inventory.

The aggregate becomes one small CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY header with schema, row count, exact byte count, SHA-256 and chunk count, followed by ordered CURRENT_PRODUCT_NVDA_INVENTORY_CHUNK base64 fragments of at most 6,144 original bytes each. Every line passes the same 16,384-byte complete-frame and exact-write/flush checks. The retained inventory JSON is bounded by the existing 8 MiB JSON cap. This is the only added frame kind.

Original file headers and payload chunks remain unchanged. Every present file is still independently re-read and compared against its retained byte count and hash before emission. The fixed 107 allowlist, absent markers, total bounds, underlying original reader, existing first-error retention and final file writer are unchanged. A later output error fails the phase, while the final JSON can retain the complete inventory. A final-file write failure remains a failure and cannot claim a complete receipt.

No driver, SCM, PnP, process owner, focus, capture, product, helper, cleanup, timeout or privilege implementation changed. The unresolved service residue is separate. The after-driver enumeration is a complete non-atomic observation with no exact image match; it does not establish a causal explanation for the remaining service key.

## Complete contracts

All eleven existing control-test methods are retained byte-for-byte, including the entire old file prefix. Five complete methods are appended:

- Reconstruct all 107 present original files, then the authentic absent-path shape, from actual bounded output; validate complete inventory bytes/hash/order, original bytes/hash/order, empty file, 16 KiB frame and 6,144-byte payload caps.
- Drive the real controller final path with the real pinned original reader/writer and controlled inventory-header or payload short-write, exception and flush failures. Preserve the exact first cleanup exception and complete 107-row final inventory.
- Refuse a real oversized original before any partial inventory or inventory frame can be published; preserve the first cleanup failure in the actual final JSON.
- Change a real original after complete scan and before payload emission; retain its original inventory witness and refuse changed payload bytes.
- Exercise actual final-file short-write and write-exception paths with a closed partial file; preserve the first cleanup error and withhold any complete-receipt claim.

Only context/final native admission is an explicit inert fixture seam. The original file reader, writer, retention function, framing and main final phase are actual production functions. No native, install, model or device action runs in these contracts.

The complete current module set becomes 180 methods, plus the unchanged helper163, for 343 total. All old 175 current method IDs remain. Twenty-five of the 26 current compile entries remain identical; only the complete control-test file pin changes. The nineteen helper compile entries and all helper163 contracts remain unchanged. No skip or reduced method selection is introduced.

## Review and execution state

All five candidate leaves have exact content readbacks. The adjacent audit records the actual 65-workflow tree, 63 byte-identity-bound prior trigger blocks and both full new workflow reads, all 47 push selector sets, separate source/native literals, and no automatic downstream listeners. Both refs were absent and both all-state PR queries returned empty at the recorded read. Publication remains with root.

This candidate has not been executed. Source343 acceptance requires both actual OS originals; any native qualification remains a separate root decision. Previous source338 acceptance and every failed native/collector original retain their original meaning.

## Exact executable leaves

- carr-library/scripts/qualify_current_product_nvda.py: d05193852977d44369df1f50f499c077dd2bda73, 49247 bytes, SHA-256 55f1b4aeb1dfed7c2edf288da2a7aa00fc30621f36d1c4e963e0d18936146a1a
- carr-library/tests/ui/test_current_product_nvda_control.py: 69c8c0eef6482171306a46b407e9ee79c652bad7, 41713 bytes, SHA-256 e412e0b0044770e8ac3c5c470881ccb4bc10a76be77d3714bcb083a2ed846f6e
- carr-library/tests/current_product_nvda_source_cases.json: 8681453828ae65cadfc1ddc76fce151cfad97d3b, 28337 bytes, SHA-256 430a7fe4a76ed799141b5d213207b416c5b945c9096bc3dba1781630a1e27f9a
- .github/workflows/res02-process-script-binding-source.yml: dbd60994d6b25572506ce28a2beb5ee8f3da290a, 6016 bytes, SHA-256 f18f58c7a287c3085b7ebf13fb10a1c54dfdaf29e2b5a26d19d315ee5543a680
- .github/workflows/res02-process-script-binding-native.yml: e89baa959c715b4f500d3ba1b552d59117d1b03e, 24378 bytes, SHA-256 b7758c6c4b09e7584a79e44b92423dc81a196d5938e6f7d809580cc93e996e0e

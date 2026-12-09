# Original T failure recovered without repeating tests

Read-only run `47384043693`, job `145219507835`, completed successfully on exact source `257bc0df67f06b97b7238d16a85f9fe37cd34093`. All 11 actual steps passed. It fetched the already-produced failed full-T artifact; it did not run application tests, controller contracts, or models.

The original full run remains **FAILURE**: `47365789504`, integrated job `145155079924`, source `a23d033720d1917d99fd27113c48e69ce02df9c2`. The recovered artifact is `15862699206`, 1,303,478 bytes, SHA-256 `a85bb0f637a4190764ab99bd3a128c2bef311182eba9bd2ee0ea3179c7d67546`.

## Exact first assertion

`A-failure.json` records `tests/sync/test_vault.py::test_parent_compare_conflicts_preserve_current_generation`, line 154: `vault.list_snapshots() == (first, second)` returned `(second, first)`. Both receipts have the exact same `created_at`, `2026-12-04T16:57:53.172527Z`. The preceding head/parent/identity and stale-head refusal assertions completed successfully. This is a recorded selected-test assertion, not the earlier pytest-subtest observer error or an outer timeout. This evidence packet does not propose or qualify a production correction.

## Complete retained bytes

`original-full-T.zip.base64` reconstructs the exact original ZIP; the final text newline is not part of the ZIP. Its 425 numbered console chunks were checked for complete ordered membership, decoded, and rehashed. The actual reader verified size, CRC32 and SHA-256 for every one of 432 archive members (9,818,308 expanded bytes). A separate pure-JavaScript check matched the complete ZIP central directory to that inventory; member decompression was not repeated.

`member-manifest.json` contains the complete actual inventory. `reader-original.log` retains every original numbered ZIP and selected-file chunk. All four selected originals were reconstructed with exact byte lengths and SHA-256 hashes. `A/junit.xml` and `A/execution.json` are absent from the actual archive, so no partial A completed count or full-suite result is inferred.

`B-result.json` records PASS for 98 cases, 474 installed Python files and the native DLL checks. `processes.json` records A exit 1, B exit 0 and both families quiescent. `bulk-result.json` remains FAIL with `merged_junit=NOT_CREATED`. The full 6,610-case merge, final required-name/271 validation, last bundle seal and standard installer were not completed by the original failed run.

`run-api.json`, `jobs-api.json` and `artifacts.json` preserve the reader's original terminal API records. `readback.json`, `reconstruction.json` and `observation.json` distinguish actual archive checks from independent reconstruction. The reader's wrapper artifact is recorded but was not separately downloaded or decoded.

No refs were changed by this evidence-retention operation. The original M and N failures remain retained in the preceding proof history.

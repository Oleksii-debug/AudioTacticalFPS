# Original Windows Reader diagnostic evidence

## 1. Exact identity and terminal outcome

The diagnostic control is `dd414d2dea77a8adb522b6e190eb6cf32e255d6b`, a sole workflow-only child of source `70fb26ae2cac8bca0a3583f19dc70c360cf1db37`. Run `47542216371`, attempt `1`, job `145742825668` started at `2026-12-05T16:39:29Z` and ended **CANCELLED** at `2026-12-05T17:14:29Z`. The archive retains the exact original API strings and all available original artifacts.

## 2. Completed scope

1. The first 11 original whole modules completed through the unchanged strict driver: **2,484 PASS, 0 FAIL, 0 SKIP**. Their measured driver times sum to 245.02 seconds.
2. All 12 uploaded ZIPs (preparation plus 11 modules) match their original API byte counts and SHA256 digests, and pass ZIP member CRC verification. Every member is independently hashed in the index.
3. The preparation receipt binds the exact source, Windows CPython 3.11.9, pytest 9.0.2 and all 30 production module hashes. These hashes match the immutable source tree.

## 3. Unfinished scope and limits

1. Module 12, `tests/reader/test_res02_desk_admission.py`, started at `16:44:49Z`. The terminal API still reports that step as in progress with no conclusion, despite its six-minute bound. There is no module 12 completion artifact or case outcome.
2. Modules 13 through 16 did not execute. There is no diagnostic summary artifact. The full job log remained unavailable (BlobNotFound on one terminal request).
3. The diagnostic isolates the stalled module/output route. It does not establish an assertion failure or the exact internal runner/process cause. It does not replace the required Reader workflow, installed owner, SAPI, NVDA or release acceptance.

## 4. Finite follow-up preparation

The archived fixture review changes only four parametrization IDs. All original payload expressions, test bodies and assertions remain identical after removal of the new IDs keyword. The largest original node ID has 1,000,093 characters; the four new IDs produce node lengths 98, 107, 102 and 108. Exact mappings, payload hashes, source preimages and byte/AST inverses are retained without printing the huge ID. The actual Windows controlled proof and original Reader workflow remain separate executions and are not claimed as passed by this archive.

## 5. Reproduction and integrity

`evidence-index.json` enumerates every archived original and SHA256. `reader-diagnostic-original-evidence.zip` contains the exact diagnostic workflow/preparation, publication and activation originals, bounded observation history, original artifact ZIPs and admitted completed-module records, terminal cancellation data, and reviewed metadata-only correction. No product runtime change, model execution or canonical owner activation was performed by this evidence commit.

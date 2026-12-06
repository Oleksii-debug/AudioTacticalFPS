# Original CARR evidence at 8ad6 — complete capture

This evidence preserves all three actual job outcomes of existing automatic CARR run 47587810275, attempt 1, at exact source `8ad6aaa133e2c3659032ac4ddb28f17471a8119f`. It is an evidence-only descendant of that source. Product files and source/owner refs are unchanged. Each original ZIP was downloaded exactly once; each job's own `tested-commit.txt` names exactly 8ad6.

| Job | Actual result | Executed scope |
|---|---|---|
| Windows native commands and draft recovery, 145886883980 | SUCCESS | 10 whole required source modules, 333 passed cases, zero failed or skipped; existing native/installed smoke steps also completed |
| Linux portable shared state and process boundaries, 145886883709 | SUCCESS | 240 distinct whole modules, 7353 passed cases, zero failed or skipped, including separately reviewed local HTTP and CLI stages |
| Windows integrated desktop, 145886884021 | FAILURE at 2026-12-06T02:04:57Z | Step 44: 284 whole modules, 283 module PASS / one module FAIL; 8474 passed cases, one collection error, zero skipped |

## Exact integrated failure

`tests/extract/test_manual_ocr_rotation_native.py:8` imports `from rapidfuzz.distance import Levenshtein` and raises `ModuleNotFoundError: No module named 'rapidfuzz'`. Its strict result is zero passed, one collection error, zero skipped, and pytest exit 2. The production-lock source inventory contains 55 packages and no RapidFuzz. This is the only failing module in the original step 44 summary.

The other eight named OCR modules actually passed 531 cases. The native-rotation module's 16 cases were NOT_COLLECTED. Earlier 43 integrated steps succeeded; later installed full-bundle, native `--require-bundled` OCR and setup gates were NOT_RUN. These originals do not establish complete OCR acceptance, a qualified final owner installer, NVDA acceptance, or product completion.

## Original bytes and identity

The three ZIPs are unchanged GitHub artifact bytes, with exact IDs, sizes and SHA-256 values in `capture-receipt.json`. Full job logs are the exact UTF-8 bytes returned by GitHub's decoded-log endpoint. All extracted-file hashes, whole-module results, and contemporaneous run/jobs/artifact metadata are retained. The integrated ZIP contains 380 files; its artifact name uses synthetic PR merge f0499c4, while its own tested commit and run head both identify exact 8ad6. No signed download URL or authentication material is included.

Public failure coordination is PR #2227, comment 7449711635. Root assigned inspect_release_gaps the one narrow existing CARR dependency-preparation correction; the capture owner did not execute a test, build or dispatch, or modify product source. Future receiving-source outcomes must retain their own identities and cannot inherit execution claims from this 8ad6 capture.

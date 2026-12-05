# Fresh public manual OCR rotation acceptance

This packet records a new, completed execution against public commit `80d66d8034a9acc95fd06056c8b3e67091757a6e` and exact tree `eabd07316dc9b54c4d22dab0885a6dd416120282`. It was captured after the host reset, directly in the persistent workspace path shown in `code-identity.json`.

## Results

The nine complete source modules passed **547 cases: 519 contract cases and 28 actual Tesseract cases**, with zero failures, skips, XFAIL or XPASS. Both strict runner processes exited 0.

| Complete module | Passed |
|---|---:|
| tests/extract/test_manual_ocr_rotation.py | 38 |
| tests/extract/test_ocr_language_detection.py | 35 |
| tests/extract/test_ocr_languages.py | 109 |
| tests/ui/test_ocr_language_dialog.py | 44 |
| tests/ui/test_res13_ocr_selector_locale.py | 293 |
| tests/conversion/test_automatic_ocr.py | 6 |
| tests/extract/test_manual_ocr_rotation_native.py | 16 |
| tests/conversion/test_manual_rotation_conversion.py | 4 |
| tests/storage/test_manual_ocr_rotation_replay.py | 2 |

The complete `tests/packaging/test_installed_bulk_qualification.py` module separately passed **28 parent cases and 45 subtests**, with zero adverse outcomes. This exercises the bulk-policy enforcement harness; it is not execution of an installed Windows bundle.

Source process wall time: 34.060613 seconds. Bulk-policy process wall time: 3.67055 seconds. Execution began at `2026-12-05T21:43:22.670447+00:00` and finished at `2026-12-05T21:44:00.402853+00:00`. Git source identity remained exact and tracked files were clean before and after execution. No product code or shared dependency environment was modified.

## Scope and evidence continuity

Actual Windows execution, native wx/NVDA execution and actual installed bundle qualification remain **NOT_RUN in this packet**. The execution platform was `Linux-6.18.64-x86_64-with-glibc2.41`, with Python 3.12.16, pytest 9.0.2 and Tesseract 5.5.0. The English, Ukrainian and OSD model sizes and SHA256 hashes were checked against this exact source's pinned catalogue before running the modules; originals are in `environment-identity.json`.

The earlier private `/tmp` owner checkout and original owner logs were lost during the host reset. Those originals have **not** been reconstructed, substituted or relabelled. Their previously reported metadata remains historical only. `source-strict.log` and `bulk-policy.log` are the new original process outputs from this public-source execution.

## Files and reproduction

- `source-strict.log`: original combined stdout/stderr for the nine-module strict source process.
- `bulk-policy.log`: original combined stdout/stderr for the bulk-policy process.
- `code-identity.json`, `environment-identity.json`: source identity, actual interpreter/dependency origins and pinned-model hashes.
- `run-metadata.json`: exact argument arrays, working directory, timestamps, process exits, elapsed times, sizes and raw-log SHA256 hashes.
- `summary.json`: parsed strict results and explicit scope limits.
- `tesseract-version.txt`: original engine version output.
- `run_acceptance.py`: the executed recorder. It refuses to overwrite the original raw logs.
- `reproduce.sh`: the exact commands and environment, directed to separate `.rerun` files for a later replay.
- `sha256-manifest.json`: SHA256 and size for every top-level packet file except the manifest itself.

The `source/` directory is the isolated sparse checkout used for this execution and is not part of the evidence-file packet. Temporary pytest/native data were kept under `/tmp`; all original logs and the packet metadata were written directly to this workspace directory throughout the run.

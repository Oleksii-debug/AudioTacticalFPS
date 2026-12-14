# RES-14 — exact Linux replay: exclusive publication

Date: 2026-12-14  
Status: **LOCAL SOURCE REPLAY PASS; Windows/installed/native/manual NOT_RUN**  
This is a repeat of an existing test ID, not an additional unique test count.

## Exact input identity

- Receiver branch: `resonance/product-completion-current-20261204`
- Receiver HEAD: `9161bd33eb3e496c9def64c8a0f587ca9fcc41c2`
- Receiver tree: `16292b340bd6c080ac85c962676d064ac4141a1c`
- Source: `carr-library/src/carr_library/file_publication.py`
  - Git blob: `9bdc1b301d6c1d71126a9db1db6730e97e7a4dc8`
  - SHA256: `c414653445289d5810f248c7de7c9ba2cd2f3c11a30b5a0a06001ace3fac23d3`
- Test: `carr-library/tests/packaging/test_res14_exclusive_publication_process.py`
  - Git blob: `fc9519ecd8c69aff2b0d27796a9ed6c9382b06f1`
  - SHA256: `8d8b4a6f38077c592f629d7e74f855cb4c99d7ea867ca0cf00cfaff62af408aa`

The local replay copied those exact two Git blobs; `git hash-object` reproduced both blob SHAs before the passing run.

## Environment and command

- OS: Linux x86_64
- Python: 3.13.5
- pytest: 9.0.2
- Runtime dependencies: none beyond Python standard library and pytest; the test intentionally loads the source file directly with child interpreters `-I -S`.

Command:

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -v tests/packaging/test_res14_exclusive_publication_process.py
```

## Observed result

- Exit code: **0**
- `test_two_actual_publishers_preserve_winner_and_recover_loser[file]`: **PASS**
- `test_two_actual_publishers_preserve_winner_and_recover_loser[directory]`: **PASS**
- Summary: **2 passed in 0.10s**

The test starts two independent child processes, releases both only after they load the exact primitive, and verifies exactly one publication and one collision for both file and directory destinations. It verifies Unicode staging paths, binary payload preservation, unchanged winner content after a collision, preservation of the losing stage, and successful retry to a separate destination.

The first local harness attempt failed because my copied parent-side newline literal was over-escaped; that was a harness-copy error, not a repository test failure. I corrected only the local copy, verified both Git blob SHAs, and reran the exact test successfully.

## Acceptance boundary

This proves the Linux source primitive and the two exact regression cases only. It does **not** prove Windows behavior, wheel/installed behavior, the full product selector, native installer behavior, or manual acceptance. The current product workflow run `49307245062` is pending on this exact receiver HEAD and has not yet materialized jobs. The test is not yet in the current 55-entry product selector; add it only after that run becomes terminal, then run the updated selector on the normal Windows/Linux product route.

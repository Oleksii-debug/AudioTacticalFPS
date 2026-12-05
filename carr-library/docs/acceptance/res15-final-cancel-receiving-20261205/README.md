# RES-15: final-source voice cancellation receiving — 2026-12-05

## DONE — exact combined source qualification

The existing PR2243 late-cancellation fix is composed onto final product source `5fe2441ce0126c24b3a492b33212c8f3d7d7bdb3`, preserving all seven previously received indexing changes, the 25-capability labels, and the indexing/retrieval separation assertions.

Only two files change: two cancellation guards in `collect_installed_voices`, and the donor's three appended parameterized cases. This is 36 insertions and no deletions. The combined UI/test blobs are `a8c29359dd6d7c3fe320f0add4f94921dfa1bd10` and `6cf19052cf8a7c988f2bfc531364ae509ca28792`; they are identical to the already composed cloud postimages at `f6178f726c5ad8d1ebf64fab037acac139380637`.

Tested local commit: `a08d0fee8819f6ef7f1bf95eebebe75f4153231c`. Remote receiving commit: `a5df74dc4b17a36d34b0d681668b1cb0a73a79ab`. Both have exactly tree `aec0eb298385f96c954d908301b6c96ce4102f4b` and parent `5fe2441ce0126c24b3a492b33212c8f3d7d7bdb3`. The remote commit preserves the tested source tree; no execution is attributed to later commit metadata.

The original PR2243 source fix was separately merged into cloud as `2fc681b0ddae1bbae2492b008bd38b3d90553c69`. The final product branch observed at `d01f84eacbb83eee3b8f81373c1aa343b4a7e4b9` still had the two exact indexing preimages, so finite final receiving was needed. Final receiving and merge readback are recorded in the existing PR2243 conversation.

## Primary before/after evidence

| Complete module | Baseline: final 5fe plus unchanged three cases | Combined fixed source |
| --- | ---: | ---: |
| `tests/language_qualification/test_catalog.py` | 32 passed | 32 passed |
| `tests/language_qualification/test_ui.py` | 15 passed, 2 failed | 17 passed |
| `tests/language_qualification/test_res15_language_boundary.py` | 11 passed | 11 passed |
| Total | 58 passed, 2 failed, 0 skipped | 60 passed, 0 failed, 0 skipped |

`baseline.log` and `fixed.log` are the original unmodified complete stdout/stderr. Baseline exit 1 contains exactly the missing-InterruptedError failures for `test_res15_late_inventory_cancellation[voices]` and `[notices]`; the `[none]` control passes. Fixed exit 0 has the strict footer `Required suites complete: 3; passed=3; failed=0` and all 60 individual case IDs.

Each run checked all 6,044 tracked input files before and after; none changed. The full local snapshot file SHA-256 values are retained in `source-identities.json`. JUnit XML was produced and consumed by the existing strict runner, which removes its temporary files; this evidence package does not claim to retain those XML files.

Working directory: `/tmp/res15-voice-cancel-on-5fe-20261205/carr-library`. Python 3.12.16; pytest 9.0.2; Linux. The same command was executed on baseline and fixed source, with separate log destinations:

```bash
TMPDIR=/tmp/res15-voice-cancel-qualification \
PYTHONPATH=src:. \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
PYTHONDONTWRITEBYTECODE=1 \
PYTHONUTF8=1 \
/workspace/scratch/638a3b4903a2/test-env/bin/python -B \
scripts/ci_check.py --jobs 2 \
tests/language_qualification/test_catalog.py \
tests/language_qualification/test_ui.py \
tests/language_qualification/test_res15_language_boundary.py
```

The baseline patch only appends the three donor cases to unchanged 5fe production source. The fixed patch includes the same cases and the two guards. Both patches, machine-readable strict results and source identities are adjacent. `SHA256SUMS` binds each retained file.

## Scope and next action

DONE: source-level cancellation after voices, cancellation while reading notices, normal completion, all existing catalog/controller/boundary cases, and preservation of the indexing additions. Independent root review checked the two guard hunks and append-only test tail.

NOT_RUN here: exact final-source Windows execution, installed-consumer language scenario, native GUI/NVDA, physical listening, and actual engine/model/language-quality acceptance. The existing final owner will include the three new cases in its existing source/installed inventory. No new owner or targeted CI run is created by this evidence branch.

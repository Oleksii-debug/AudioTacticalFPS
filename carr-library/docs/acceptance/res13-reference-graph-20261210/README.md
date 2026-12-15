# Complete authority of a saved source graph

## Observed defect and correction

A saved answer can be selected as a source of another answer. Previously,
`SavedEvidenceStore._reference_membership` authenticated its checksum and
primary quotation but ignored its own independently recorded sources.
Consequently, a later answer could reopen, be yielded by the topic iterator,
and authorize a further saved answer after a secondary historical original
was missing, changed, or no longer independently attested.

The correction walks the complete immutable dependency graph before accepting
the selected snapshot. Iterative postorder traversal avoids recursive call
depth and repeated expansion of shared dependencies within a verification.
Each node retains the same workspace/topic/checksum/anchor checks. Metadata
and actual historical source reads remain authoritative, and cancellation is
checked around each transitive read. Notes and archive visibility keep their
existing behavior. No stored payload or checksum is rewritten.

## Exact local evidence

- Baseline: `0e7dcb255dfbc1ce60077f197780858107df28a4`.
- Product correction: `40d6583b2e27189b9057c0d2c8f12c012098aa47`.
- Original `local-before.xml`: 9 failures and 1 pass on unchanged production.
  The failures demonstrate get/iterate/save accepting invalid nested sources
  and missing the nested cancellation boundary.
- Final `local-complete.xml`: 108 test cases passed, plus 14 unittest subtests;
  no failures, errors or skips. JUnit reports 122 including those subtests.
  The complete run took 22.817 seconds on Linux, Python 3.12.16, pytest 9.0.2.
- Eleven new final cases include the initial ten and an additional valid
  80-generation chain that must retain the secondary original's authority.
- The seven complete modules are the exact list in
  `.github/workflows/res13-saved-reference-graph.yml`.

The command was:

```text
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 /workspace/scratch/412d60ddc6ad/verify-venv/bin/python -m pytest -q -p no:cacheprovider tests/reader/test_saved_reference_graph.py tests/reader/test_saved_evidence.py tests/reader/test_span_snapshot.py tests/reader/test_saved_span_compatibility.py tests/research/test_saved_evidence_read_bounds.py tests/storage/test_backup_merge.py tests/reader/test_res11_evidence_admission.py --junitxml=/workspace/scratch/412d60ddc6ad/platform-reference-complete.xml
```

One earlier attempt to collect the expanded suite stopped because the sparse
checkout omitted `tests.assistant`, a fixture dependency of the backup suite.
After fetching the declared fixture directories, the full command above ran
unchanged and passed. That setup error is not a product failure or a pass.

The two product/test files were independently re-read byte-for-byte from GitHub
after local disk exhaustion prevented the first local staging attempt. No
code file or JUnit was truncated. The final patch changes only
`research/saved_evidence.py` and adds `test_saved_reference_graph.py`.

## Acceptance boundary

This is a source-integrity and persistence correction. No model was loaded or
called; existing semantic answer-quality failures remain. New Windows/Linux
CI results must be consumed separately at their exact head. No whole-plan,
common-candidate, physical/NVDA, signed installer or final-release acceptance
is claimed by these local tests. Existing D13 scoped DONE evidence is retained;
this material successor needs its own qualification before integration.

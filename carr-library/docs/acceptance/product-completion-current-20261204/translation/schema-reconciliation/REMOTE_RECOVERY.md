# Translation checkpoint recovery after execution-host loss

Recovery recorded: 2026-12-05 00:28:53 UTC.

SOURCE QUALIFICATION DONE: 23 distinct complete modules, 908 passed cases, 0 failures, 0 skips after the correction. Fresh installed acceptance for the corrected composition is NOT_RUN. Current combined Windows native acceptance is NOT_RUN.

## Exact recovered files

| Path under carr-library/ | Git blob | SHA256 |
|---|---|---|
| src/carr_library/assistant/translation_state.py | 7decdd35a3dff93e3ed7c3e023e14fb5b6376ad1 | c3e32c85b2fff1217f6dbdf9b0875deea1fae11918d86a0c6f68c9d6bcc88de7 |
| tests/loopback/test_translation_schema_convergence.py | deb47afa5c4a35d44f787adec14499fff8a48ddf | b514cc208aca11fc59e3e109d27d47502786c3f737760fd2669562c3cee31359 |
| tests/loopback/test_res12_qwen_versioned_backup.py | 9d205e5fd010165927d83809f9b1cf066baa1921 | 8d52649a9e0ad08ee2e07190385f181cd64d2031fa85dc140bc374488c2e31c8 |

The state file was reconstructed from immutable d7e9955f215777ad15e674edfda59ff6986d867f and the exact four qualified edits. The convergence test was reconstructed from immutable 91bdec2d76a6f314b87238a5a1bd32863c5cdec6 and the exact qualified expansion from 13 to 22 cases. The mixed-backup fixture is byte-exact to 91b. All three SHA256 values match hashes computed on the local qualified files before host loss; pure JavaScript SHA256/SHA1 implementations were checked against standard vectors and the original input hashes.

## Preserved behavior and actual local results

Qualified writer versions remain Qwen6 and HyMT7. The reader accepts Qwen5 with its historical splitter, Qwen6/7 with their existing current splitter, and HyMT6/7 only through exact provider/model binding. Historical HyMT4 keeps its generic partition. Reading never renumbers a checkpoint, rewrites accepted receipts, or restores provider authority.

| Strict source invocation | Modules | Passed | Failed | Skipped | Exit | Seconds |
|---|---:|---:|---:|---:|---:|---:|
| Four explicit loopback modules | 4 | 141 | 0 | 0 | 0 | 19.48 |
| Offline light modules | 16 | 701 | 0 | 0 | 0 | 8.71 |
| Offline capacity-sensitive modules, serial | 3 | 66 | 0 | 0 | 0 | 64.40 |

Selection: the 21 modules in the original committed translation21-selectors.txt, plus tests/loopback/test_translation_schema_convergence.py and tests/loopback/test_res12_qwen_versioned_backup.py. Each module appears once; the staged-wheel module contributes its 66 cases once. Numeric-loopback servers provide synthetic protocol responses, not a new model-inference or translation-quality result.

Before correction, 24 executed cases gave 13 PASS and 11 FAIL: nine rejected Qwen7 checkpoints and two exposed the existing fixture's missing model positional argument. An earlier controller admission refusal executed zero tests and is separate. The controller owner subsequently admitted only these two exact fixture selectors. Independent static review by integration_review accepted the four-hunk production change.

## Checkpoint boundary

This is a recovery checkpoint based on tree 64c60eed95e1f3bd2a2d68b20968b6851f15e558, containing only the three owned files and this record. It is not asserted to be the entire shared working tree that produced the 908 source passes: the separate controller allowlist changes and other workers' current fixes must also be composed by the integration owner.

Raw baseline/final logs and per-module receipts were saved before host loss under carr-library/docs/acceptance/product-completion-current-20261204/translation/schema-reconciliation/ in the local working tree. Those raw files are not recovered into this checkpoint; recover or rerun them when execution returns. Historical d7 installed evidence remains historical and is not relabeled as acceptance of this correction.

Next required action: compose all reviewed fixes, build and verify a fresh exact wheel, run the identical 23-module installed selection, and bind any native Windows result to its actual final source. No branch, commit, pull request or ref was changed while creating this checkpoint.

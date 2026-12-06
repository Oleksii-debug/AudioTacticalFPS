# DONE — snapshot integrity Windows follow-up (#2522 / #2506)

This receipt closes the snapshot module's Windows source and installed-package follow-up on source **`8ad6aaa133e2c3659032ac4ddb28f17471a8119f`**, owner **`f8693bcafe4a33a9ed66b7eb474cc316ff89b78e`**.

Original execution: [run 47588570236, attempt 1, job 145889315755](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47588570236/job/145889315755). The existing canonical terminal log was reused read-only. Its identity is **6,894,491 bytes**, SHA256 **`3b6920b8c44516d212c174cee668b19565c0b33f3f077fa315e80ebdd977cf71`**. This publication contains derived results and line locations; it does not export the complete owner log.

## Observed component results

`tests/audio/test_res12_snapshot_native_stamp.py` has the same **27 unique case IDs** in both phases, matching the retained historical fixture.

| Existing group | Windows source | Windows installed |
|---|---:|---:|
| Copied-source stamp and damage controls | 12 PASS | 12 PASS |
| Actual Windows timestamp-preserved byte mutation | 3 PASS | 3 PASS |
| Bounded copy plus final content read | 6 PASS | 6 PASS |
| Controlled equal-stamp real-byte regression | 2 PASS | 2 PASS |
| Stop during final content verification | 1 PASS | 1 PASS |
| Stop at native recheck | 3 PASS | 3 PASS |
| **Complete module** | **27 PASS, 0 FAIL, 0 SKIP** | **27 PASS, 0 FAIL, 0 SKIP** |

The original log binds source and owner at line 296. Module results are at source line 16743 and installed line 40182. Installed line 40138 reports exact source-byte identity for 489 declared Python files. Source Python is 3.11.9; installed bundle Python is 3.11.18; both report win32.

The three actual Windows cases cover asset, cache and render members. Their unchanged assertions require real byte changes while ordinary identity/timestamps remain, backup rejection, no target/stage residue, successful retry and archive CRC/content/hash checks. **Native equal ChangeTime is not observable from this pass log:** those cases do not require native-stamp equality, and their successful captured stdout stamp values are absent. The two controlled cases with mocked stamp 7 and real byte mutation are a separate proof category.

## Retained source and historical proof

The existing exact-source postimage review is reused; retained reviewed local files were rehashed to the same blobs:

| Path | Git blob |
|---|---|
| `carr-library/src/carr_library/audio/backup.py` | `740eae65d48110084d121fd92af294f60a382f75` |
| `carr-library/src/carr_library/ui/audio_studio.py` | `2d6906eff2cca29c7ec819deaa7f2150d637109d` |
| `carr-library/tests/audio/test_res12_snapshot_native_stamp.py` | `bd7c262f6229c9afb136e1f773bd5dd8b7236132` |

Historical portable qualification remains **468 PASS, 0 FAIL, 0 ERROR, 3 original Windows SKIP**, 471 unique IDs across 22 modules, on candidate `612659a4bc030ef3002458dff7491b688b518f88`. Its [immutable proof](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/7f4d4b3e2b6008e68c6b81621ddbc3af052e2c55/carr-library/docs/evidence/res12-snapshot-final-content-2522-20261205) remains unchanged. The separate original two-case controlled-stamp baseline/fixed proof remains 2 FAIL then 2 PASS; it is not added to the 468 whole-module passes.

## Overall owner status

The source phase completed **300/300 suites PASS** (line 16917). Installed qualification completed **331 suites: 330 PASS, 1 FAIL** (line 40359). The unrelated `tests/extract/test_runtime_identity.py` module recorded **17 PASS, 1 FAIL, 0 SKIP** (line 39874), failing `test_real_default_model_change_and_pinned_rejection`. The job exited 1 (line 40360).

**This is DONE for the recorded snapshot component; overall owner remains FAILED and final product admission is not granted.** Results are not transferred to a later source or owner. Physical-keyboard/NVDA acceptance is not established by this module.

[Structured receipt with every case ID, outcome and original log location](owner-f869-native-followup.json). The original private derived receipt remains unchanged at 19,416 bytes, SHA256 `9934c419e219a80b7cdacbae6b3de05d243045385cf5b0deb5306ec84add1fd3`. No new capture, test run, model execution or production change was performed for this follow-up.

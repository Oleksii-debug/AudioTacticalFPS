# Canonical native run on efca: stopped before feature gates

**Observed result: FAIL in all four lanes.** Run [46156904691](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904691), attempt 1, checked the exact application commit `efcaeaa77535c9227f04185cf15d175661598fca` and tree `a58d732c7170eadb9ad3d665763a78fd67a64048`. The run completed on 2026-11-28 at 15:23:38 UTC. This record covers this four-lane workflow only.

Every lane failed at step 12, **Check the installed application through its self-test entrypoint**, before any selected application native feature probe ran. The actual installed traceback enters `self_test → app.backup → create_backup → snapshot_pending → _entry` and ends at `pending_backup.py:186`:

```text
UnboundLocalError: cannot access local variable 'file_identity' where it is not associated with a value
```

The input at that point was the self-test backup's `imports.sqlite`. Current source establishes the mechanism: a branch-local import shadows the existing module-level helper, so the ordinary-file branch reads the local name before assignment. These four traces directly establish the `_entry` failure. They do not independently observe the adjacent `_copy` failure documented in the separate repair evidence.

## Actual jobs and retained artifacts

| Lane | Job | UTC start–finish | Result | Artifact | Bytes |
|---|---:|---|---|---:|---:|
| workspaces | [141015453755](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904691/job/141015453755) | 14:54:24–14:55:51 | FAIL at step 12 | 15268256548 | 249,138 |
| reading | [141015453992](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904691/job/141015453992) | 15:01:53–15:03:08 | FAIL at step 12 | 15268705443 | 250,772 |
| assistant | [141015453960](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904691/job/141015453960) | 15:16:34–15:17:57 | FAIL at step 12 | 15269390015 | 249,140 |
| media | [141015454124](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46156904691/job/141015454124) | 15:22:09–15:23:38 | FAIL at step 12 | 15268313994 | 253,813 |

All four uploaded artifacts were matched to their exact API IDs, sizes and SHA256 values in the uploader output. The [machine-readable record](canonical-native-efca-observed-results-20261128.json) retains all four complete step inventories, decoded-log hashes and lengths, exact tracebacks, emitted prerequisite receipts, source bindings and artifact digests.

## What completed

Each lane compiled **1,288 source and regression files**, validated the six declared entrypoints, installed the application in a fresh environment, matched every one of the **56 production dependency pins**, and passed the native pywin32 ABI prerequisite. The runtime reports identify CPython 3.11.9, SQLite 3.45.1 and wxPython 4.2.4 on Windows.

Each lane also emitted its source-bound **before** binding summary: **2,176 tracked files and 498 installed package files**. The workflow producer validates the complete Git-byte inventory and installed package closure. This review independently reconciled the compact summaries and 15 selected producer/contract source bindings; it did **not** open the artifacts' complete binding maps or directly rehash the installed runner files.

The reading lane prepared the separate code-only Spylls component. Its entire repack receipt matches the pinned backend declaration, and the installed verification reports 21 source files. No dictionary or language-quality claim follows.

The media lane prepared the exact FFmpeg 9.1 prerequisite. Its emitted 45-file digest/size inventory matches the current source lock, and its native verification reports PASS, 586 enumerated filters and all 27 required filters. The recorded FFmpeg upstream commit is the dependency's source identity, not the application's. Application media, book and playback probes remained skipped; physical playback and redistribution rights remain unqualified.

## What did not run

All **13 selected feature steps** were skipped: four reading, three media, three workspaces and three assistant steps. The after-binding step was also skipped in every lane. This run therefore does not establish feature PASS or unchanged before/after identity. Artifact upload and checkout cleanup completed successfully.

No artifact ZIP was independently read, extracted, imported or executed for this record. Full integrated-main acceptance, manual Windows/NVDA use, physical audio, real models, a real corpus and distribution rights are outside the observed result and remain unqualified here.

## Repair boundary

The independently reviewed [ff79e4a repair](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/ff79e4af52967163b9e36d343539fbf3c164b0ed) removes only the two redundant local imports in `_copy` and `_entry`, preserving the current helper and ownership checks. Its source review is **SOURCE_GO_NOT_EXECUTED** in this record. The repaired source requires its own actual collection and runtime results; this failed run supplies no successor PASS.

# efca: observed capacity and contract cohort checkpoint

The observed cohort has failed. At the 2026-11-28 15:41:26 UTC checkpoint, 13 jobs had completed with full logs: two passed and eleven failed. The separate capacity job **141015454254** remained queued. The dependent large-corpus matrix job **141026314252** was skipped after its prerequisite failed. This document does not assign a future outcome to either the queued job or a repaired source head.

The qualification source is `efcaeaa77535c9227f04185cf15d175661598fca`, tree `a58d732c7170eadb9ad3d665763a78fd67a64048`. All six runs use attempt 1 of the same pull-request head. The complete machine-readable evidence is [efca-capacity-owned-cohort-observed-20261128.json](efca-capacity-owned-cohort-observed-20261128.json).

## Actual completed outcomes

The numbers below are passed / failed / skipped test occurrences. They retain repeated source and installed execution; they are not a deduplicated feature count.

| Job scope | Job ID | Test occurrences | Actual job result |
| --- | ---: | ---: | --- |
| Capacity validation / Ubuntu | 141015454400 | 6 / 3 / 0 | FAILURE |
| 513 MiB queue / Ubuntu | 141015453566 | 56 / 0 / 0 | SUCCESS |
| TXT/PDF 2048/2048 / Ubuntu | 141015453714 | 52 / 44 / 0 | FAILURE |
| TXT/PDF 257/129 / Ubuntu | 141015453849 | 52 / 44 / 0 | FAILURE |
| TXT/PDF 257/129 / Windows | 141015453850 | 52 / 44 / 0 | FAILURE |
| 513 MiB queue / Windows | 141015453956 | 56 / 0 / 0 | SUCCESS |
| TXT/PDF 2048/2048 / Windows | 141015454007 | 52 / 44 / 0 | FAILURE |
| Managed update / Windows | 141015453625 | 334 / 14 / 0 | FAILURE |
| Portable shared / Ubuntu | 141015453515 | 4224 / 238 / 0 | FAILURE |
| Trusted / Windows | 141015453570 | 223 / 7 / 0 | FAILURE |
| Trusted / Ubuntu | 141015453832 | 222 / 7 / 1 | FAILURE |
| V3 contracts / Ubuntu | 141015453450 | 1370 / 59 / 0 | FAILURE |
| V3 contracts / Windows | 141015454018 | 1370 / 59 / 0 | FAILURE |

The six run IDs are capacity **46156904706**, large sources **46156904653**, managed update **46156904582**, portable shared **46156904624**, trusted client **46156904591**, and V3 contracts **46156904570**.

### Portable failure partition

The portable job emitted all 190 suite receipts: 147 PASS and 43 FAIL, with **4,224 passed, 238 failed and zero skipped cases**. Its complete CASE_START Counter contains 4,462 occurrences and 2,342 qualified function identities.

All 238 failed summary occurrences are preserved in a disjoint partition:

- **197 directly surfaced the file_identity error:** 194 explicit UnboundLocalError summaries and three assertions containing the same underlying message.
- **Two masked failures are confirmed cascades.** The incremental-backup CLI assertion retains the subprocess stderr containing the same exception. The sync publication fixture first encounters that exception before publication, then its injected lock-release OSError masks it.
- **39 independent failures** remain separately assigned: capacity seven, root nine, native five and payload eighteen. Their exact failed identities and messages are retained; none was dropped from the result.

The two redundant local imports in pending_backup were removed in reviewed source component `ff79e4af52967163b9e36d343539fbf3c164b0ed`. The shared module-level file_identity owner and all path, identity, cancellation and byte checks remain. That source review is not a runtime PASS.

### V3 source, installed and loopback phases

Both operating systems produced the same complete failed-case occurrence multiset. Each emitted:

| Phase | Suites | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Source | 29 | 692 | 27 | 0 |
| Installed | 28 | 627 | 27 | 0 |
| Installed loopback | 2 | 51 | 5 | 0 |

Of the 59 failed occurrences per host, 44 expose file_identity directly and 15 repeat the already assigned fixture or translation failures. There is no newly observed Windows-only failed identity. Each phase has its own complete Counter and digest in the JSON evidence.

### Capacity, large source and installer limits

The capacity validation job passed four indexed-locator cases and two benchmark cases, then failed two searches with the existing per-operation budget refusal and one backup case with file_identity. The actual large corpus matrix did not run. The reviewed benchmark correction uses the existing 60-second per-operation ceiling while retaining the overall deadline.

Each of the four TXT/PDF jobs produced 52 PASS / 44 FAIL / 0 SKIP in its installed contract gate. All 44 failed summaries expose file_identity. Their subsequent physical large TXT/PDF fixture steps were skipped, so these jobs do not establish the requested size measurements.

Managed update reached ten source suites, with 334 PASS / 14 FAIL / 0 SKIP. All fourteen failures expose the same backup defect. Its only binding receipt is the source phase with 2,176 tracked files and zero installed package files. The later compiled, native and update stages were skipped.

### What the two successful queue jobs actually establish

The Ubuntu and Windows 513 MiB queue jobs each passed 56 installed cases and all eleven exact producer checks. They physically wrote and retained **537,919,532 bytes**, representing **268,959,744 PCM16 mono frames**, with SHA256 `639ade9a011316f226aeafd9e453a21183ffaea75e2c42ba1fd3fe3bf6f92b79`.

The actual flow restored inert historical queue bytes, explicitly imported them into the project-scoped managed queue, verified independent unaliased PCM, created a complete backup and restored it under a new root with identical retained bytes. The separate global playback queue remains a distinct owner. Audio output, NVDA and 4 GiB capacity remain **NOT_RUN**.

### Trusted-client platform boundary

Windows passed all 31 entitlement cases. Ubuntu passed the thirty portable cases and skipped the one test explicitly restricted to the real Windows Credential Manager. The strict runner correctly treats that skip as a failed suite; it is preserved as an actual skip.

Both hosts separately failed seven installation cases on file_identity. The later dedicated Windows vault and native UI steps were skipped after the source failure. Reviewed workflow-only component `4d0f060be6d8b376972bd0882e0e62bc5d1d5272` keeps the complete 31-case Windows module and selects the exact thirty portable cases on Linux, while preserving strict zero-skip acceptance and the mandatory Windows steps. Its future execution is **NOT_RUN**.

## Raw and source evidence

The JSON retains the complete API step outcomes, exact raw decoded-log UTF-8 lengths and SHA256 values, every emitted suite receipt, all failure summaries and ten distinct complete Counter maps. The six workflow bytes were independently fetched and hashed. Expected Git bindings for all 213 observed test modules were resolved from the immutable efca tree.

Twelve jobs emitted both before/after headers covering 2,176 tracked and 498 installed-package files. Managed update emitted only its source header. These are actual source-bound producer receipts; full archived binding maps and raw JUnit files were not independently opened. Windows jobs used CPython 3.11.9 and Ubuntu jobs used CPython 3.11.18 as reported by setup.

All thirteen artifact IDs, sizes and digests agree between the uploader and GitHub API:

| Job scope | Artifact ID | Bytes | SHA256 |
| --- | ---: | ---: | --- |
| Capacity validation / Ubuntu | 15268594552 | 374259 | `b10c48d5c09bd72ae243c361b246e1ce4ab3d3d1f6c075a87fdfefc84f26a990` |
| 513 MiB queue / Ubuntu | 15268158018 | 376343 | `e4bbe3e6a52903723063187fb7b5c22e3e8e31ede1947f80e8f58647f9aad314` |
| TXT/PDF 2048/2048 / Ubuntu | 15268886886 | 384350 | `2cef1f34be8f55317fb6193dac9f7fd1d1e4cf16bce93b3ff411eee400400890` |
| TXT/PDF 257/129 / Ubuntu | 15268163676 | 384387 | `07dbe3360f39167336e75e806a16e4910e65a225d5bb2a31bf649044f07cb3cf` |
| TXT/PDF 257/129 / Windows | 15268486516 | 385207 | `df831009556b8baff46b105c36cf9346ab17a28045066ef5f1aa6a2c1e693a64` |
| 513 MiB queue / Windows | 15269306208 | 376837 | `2744fa1f27e5359bfe2fa65a82486c408080bca0a4fa9db4598286969aa6dd67` |
| TXT/PDF 2048/2048 / Windows | 15268568733 | 385274 | `21d0257460c47569bf5610b2b177e8612f5c698b1800c072b69bf04b3b32341e` |
| Managed update / Windows | 15269065513 | 174092 | `58dadb8dc0271fb93793116c29d4f57eeb9679e76fefec7528cffca79efc7e6d` |
| Portable shared / Ubuntu | 15268655924 | 537363 | `cdd567e70c61d226f605ee36e7176a36c38cb34c771b75bc938398509fbf3a5c` |
| Trusted / Windows | 15269060994 | 381430 | `2bbef7adce5e6c72bd9c79979f0488c6f9ae0c6721822db2e14b359d69a882f5` |
| Trusted / Ubuntu | 15268918782 | 380865 | `20b11ce94699fc81d1650619882e92ec751a59db0b04b8435f6fd8a0d66bd8f2` |
| V3 contracts / Ubuntu | 15268306273 | 433930 | `6a29e093c5c684a88b7d7eb546e076f6a05cd5b1c0013974dd9bf6d7a455e8d7` |
| V3 contracts / Windows | 15268504545 | 436558 | `a1bee8ba7acd6ba406c55ac5cf9780296e31ecc5ec199aec2d95352732865b3e` |

No artifact ZIP was downloaded or decoded. The proof component changes only these two evidence files. It does not change source, tests, workflows, references, pull requests or runs, and transfers no earlier PASS to a later candidate.

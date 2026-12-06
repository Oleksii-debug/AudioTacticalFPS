# Published RES08 Resume qualification evidence

This directory preserves the completed current-source qualification for source-only receiver `6cd6e15b028a232c1e26c3dd8a540210cd52ce11`. Its publication is evidence retention only; B0DB owns final source composition and the product producer. The ZIP and manifest below are the exact original local package. The archived README retains its packaging-time local status; repository publication does not change any recorded test outcome or execution scope.

Archive: 807946 bytes; SHA256 `dd753829a6c624449e73ea97566ad4e79fc35b8055699a32cab5d64bfef5d8dd`; Git blob `14a67d0874e9aa61c419c199738a8283169e61f7`; 69 members. Manifest SHA256 `e3772b929006d15454895e4167e042e3f7de37cd6051ef0efc46ffc518bb349f`.

---

# RES08 Resume capacity — current-source qualification originals

This is a local evidence package for the completed, finite source qualification.
It does not elect a product source, change any ref, or start a workflow.

## Exact source and receiver

- Current source: `90e20fd05691378d2badc6a046842095918cf933`; root tree `3a5acf720930845a8be53c6e40b0e833fbadea1f`.
- Inactive source-only receiver: `6cd6e15b028a232c1e26c3dd8a540210cd52ce11`; root tree `76aa1599b00a27bcb2ee60687941339bc3f410c9`;
  sole parent is the current source above. The recorded primary readback verified
  both complete postimages. No branch/ref was changed by that publication.
- Its only paths are `carr-library/src/carr_library/audio/media_conversion.py`
  and `carr-library/tests/audio/test_media_conversion.py`.
- Runtime blob: `028cb6b2b86119ecc74444a3f71672ef596d6a36` →
  `af23b3ca1a16956b2ebeef5cd1ac61c989967908`.
- Test blob: `51085a6286d11fa3e1e7e63f872ddcfa80dd1ae5` →
  `47171342a2de60f4b1971e77cca209a02337e0f5`.
- Donor PR2598/head `dea96bc447e48bf7df75ecd4719d3340ae07433d`
  supplies the finite run-method correction and seven appended service scenarios.
  Its workflow change and claimed 11-case projection are not received or reused
  as this qualification's result.

## What the actual execution established

The same whole `tests/audio/test_media_conversion.py` ran twice on Linux with
CPython 3.12.16 and actual FFmpeg. The unchanged strict driver has blob
`31dc0af937c946d2cca84ba129e4897b1713968d`. Original command, environment, native binary identities,
stdout, stderr, XML, case rows, execution receipts, and before/after input maps
are retained unmodified for each phase.

Baseline means exact current-source runtime with the **same received test
postimage**: 44 passed, 6 failed, 0 errors, 0 skipped; exit 1;
21.258252143859863 seconds. Fixed changes only the run-method runtime hunk:
50 passed, 0 failed/errors/skips; exit 0; 22.021941423416138 seconds.
The six original baseline failures remain failures in the archived evidence.

Both phases have the same 50 unique ordered IDs. Their newline-joined UTF-8
identity SHA256 is `f65ea6650c109687eb1d96f4ed36bbaa7cedd31df95d12b7387a73089d0195b7`. Each of the 570 admitted inputs remained
byte-identical within its phase: all 544 current source files, 22 bootstrap
files, pyproject, conftest, strict driver, and the received test module.
This was a complete current runtime mirror, not a whole-repository checkout.
Across phases only the runtime file differs; the test postimage and strict
driver are identical. No prepare-boundary module was replayed.

All prior 43 service cases, including the five earlier Stop cases, are retained
unchanged and pass in both phases. `prior-43-identity/` contains the original
51-row case record from the earlier prepare qualification, its execution/input
receipt, and the original 43-case XML. `case-retention.json` records the exact
module filter: the other eight historical prepare cases are excluded from the
current 50. This filter can be reproduced by the retained packaging script
without executing any product code or collecting tests.

The runtime review confirms that only `run()` changes; prepare, signatures,
other methods, the earlier Stop behavior, and all outside bytes are preserved.
Both verified-results calls retain the pure
`content_cancelled=lambda: stopped(observe=False)` fence. The existing test file
is an exact byte prefix and the donor's 146-line addition is unchanged.
Forward and reverse patches are included.

## Independent review and separate composition metadata

`res08-resume-current/static-independent-review.json` records static ACCEPT.
`qualification-independent-review.json` records final evidence ACCEPT with
SHA256 `b578950256f6e983d4943a36a4b32206fb8ed359ff037ab56c92bba6839f931a`. That review checked all 24 execution originals,
both raw XML/logs, the input maps, and the final mirror. No further execution or
review is part of this packaging operation.

The composed bulk helper, patch, and receipt are included as **separate,
unexecuted composition inputs**: A7319/B133/total7452, helper blob
`26221a268f332e040305f86180ed80b27595ea0c`. That helper is not a path in the
two-file receiver. These counts are not a bulk PASS claim and remain under
B0DB's source/owner composition authority.

## Scope limits and archive integrity

This evidence establishes the stated Linux source-module result only. This
qualification performed no Windows/native, installed delivery, model, device,
listening, or NVDA acceptance. Donor Actions metadata is an original historical
snapshot, not a new native result. No logs or artifacts were downloaded again.

All current local originals, scripts, primary preimages, donor inputs,
postimages, projection/qualification receipts, maps, diffs, source-only receiver
identity, and both completed independent reviews are included. The source
commit and complete primary tree map are retained for binding; the archive
does not duplicate all unchanged runtime files from their durable source.
The actually executed strict driver, pyproject, and conftest bytes are included.

`originals-manifest.json` lists sorted payload members with byte counts, SHA256,
Git blob identities, and original paths. It excludes only its own self-hash;
its exact bytes are included in the ZIP. The ZIP has no symlinks, caches, or
compiled files and cannot include itself. Packaging verifies every member's
CRC and exact bytes, then re-reads original inputs to detect changes.
`packaging-receipt.json` outside the ZIP records the final ZIP and manifest
hashes and member counts. This evidence package remains local and is not a
source-election or integration dependency.

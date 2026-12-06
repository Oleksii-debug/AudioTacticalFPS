# Published RES08 postcheck fixture qualification evidence

This directory preserves the completed one-path source qualification for receiver `6cd8bcba626fc6a0680590d523ffa3a68dd78f89`, sole actual source `0ee988faac53fe7899fe9fa1b6d3481211432ede`. Publication is evidence retention only. The original package contains this receiver's own newly executed local baseline/fixed results; no private CARR logs, artifacts or extracted originals from647 are republished. Its archived README retains its local-packaging-time status. The source composer can continue independently of this publication.

Original ZIP:459352 bytes,55members,SHA256 `b35df7dc8dfa76996b48189a86886830b370e19f33c69aedd74153482d32e706`. Original manifest SHA256 `cc84e54d9e700eaa61b4a602f074f684d89de8b737d3a9da55859c101c27ed2c`.

---

# RES08 post-completion fixture — own current-source qualification

This local evidence package preserves our newly executed baseline/fixed
qualification and the exact one-file fixture receiver. It does not elect a
source, change a ref, or start a workflow.

## Source and finite correction

- Current source: `0ee988faac53fe7899fe9fa1b6d3481211432ede`, root `19bd2cd522d55e5f0574dfea930d6b545dbd075d`.
- Source-only receiver: `6cd8bcba626fc6a0680590d523ffa3a68dd78f89`, root `8bcfb806458906887d8057a9cd73ccc393bcbb36`;
  sole parent is the current source above. The included receiver receipt records
  complete remote postimage verification and zero branch/ref changes.
- Only changed path: `carr-library/tests/ui/test_media_conversion.py`.
- Fixture preimage `63cdc80ae575a2927db184c7ed0d046117f2ced8` → postimage `1b2fc0aaa27bd0842fb4e070dbd183919b5aeded`; 11 added/3 removed lines.
- Both production files remain unchanged: audio service
  `af23b3ca1a16956b2ebeef5cd1ac61c989967908` and UI
  `022af4aedd0bf71ad1745213a504207d268f62d3`.

The previous test injected Stop/library change on a global verification-pass
ordinal. The received service capacity review added an earlier verification,
so that ordinal no longer represented post-completion verification. The
fixture now wraps only its Harness instance's original bound verify method
with a try/finally Event. The signal requires both that phase Event and the
existing final-content-check Event. UI start calls verify after run returns.
The wrapper delegates all original arguments and always clears its Event.

All five assertions are identical in text and AST, including complete status,
three completed results, Verified 3/3, and the closed stale session. Both test
IDs/decorator, existing recheck/content_hash helpers, and every byte outside
the affected function remain unchanged. Exact forward and inverse patches,
primary preimages, postimage, and the static projection script are included.

## Actual independent local execution

The unchanged strict driver `31dc0af937c946d2cca84ba129e4897b1713968d` executed two whole modules on Linux:
`tests/ui/test_media_conversion.py` (135 cases) and
`tests/audio/test_media_conversion.py` (50 cases), with actual FFmpeg and
CPython 3.12.16. No modules or cases were appended by this fixture correction.

Baseline: **183 passed / 2 failed / 0 errors / 0 skipped**, exit 1,
22.054189443588257 seconds. Fixed: **185 passed / 0 adverse**,
exit 0, 22.869641542434692 seconds. The baseline's two original failures
are retained unchanged. This package's baseline is an actual new run on the
exact current source; it does not substitute or re-export another lane's run.

Both phases executed the same ordered 185 unique IDs; identity SHA256
`f476000ff95db86ba67e44b3de2a8b0ec856ae5502393b8088870a745a8007b9` (UTF-8 newline-joined module::name, final LF).
All 574 admitted inputs were byte-stable within each phase: 544 source files,
22 bootstrap files, and eight required test/configuration/support files.
Across phases only the single UI test file differs. All runtime and service
test bytes are identical. This is a complete current runtime and required
helper closure, not a whole-repository checkout.

Original stdout/stderr, four XML files, case rows, commands, environment,
FFmpeg/ffprobe identity receipts, input maps and execution receipts are
included. The materialization and qualification scripts are retained, along
with exact strict-driver/configuration/helper source bytes from our own run.

## Independent reviews and scope

Static review status: `STATIC_ACCEPT_PHASE_FAITHFUL_FIXTURE_ONLY`;
SHA256 `0e006dc24b3bb279ae1bb6acec54fa7fb0e5388314469540d2984a111236fd40`.
Actual qualification review status: `ACCEPT_SAME185_ACTUAL_BASELINE_AND_FIXED`;
SHA256 `d754a39aa88386acdca9ad289940a7352f5bc75b7cfacfb9db208f3516ed9072`.

These are Linux source-module results. No Windows/native installed delivery,
model, device, listening, or NVDA acceptance is claimed. No selector or
configured case-count change belongs to this one-file receiver.

Only our new local qualification originals and public current-source inputs
are packaged. No historical 647 Linux log, artifact ZIP, extracted text, or
`res08-completion-observed` diagnosis receipt is included. A static review's
historical locator/hash remains a factual reference only; the referenced
receipt is not opened or copied by the packaging script.

## Integrity and reproduction

`originals-manifest.json` lists sorted payload paths, original locations,
sizes, SHA256 and Git blob hashes. It excludes its own recursive hash and is
included unchanged inside the ZIP. `package_evidence.py` preserves exact
bytes and sorts archive members; it runs no test or product code. Every member
is compared byte-for-byte and checked for CRC, then originals are re-read to
detect changes. No symlinks, caches, compiled files, or archive self-inclusion
are permitted. The external `packaging-receipt.json` binds final archive and
manifest hashes. This local durability work is not an integration dependency.

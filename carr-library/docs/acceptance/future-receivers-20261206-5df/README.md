# Qualified future receivers — retained originals

**DONE: local archive verified.** This packet retains two separately qualified, inactive receivers based on source `d6678390a033f63452f77255c66375340cb70ba7` (root tree `6721bd5dfd03836f3e7daaa25a55c6c2cf5b44c8`, product tree `09db22cae9ac0f19f5c81ba5e0bd6adb2255588d`). Neither receiver is present in that baseline. This archive does not elect a new source or change an owner/ref.

## Exact archive

- File: `qualification-originals.zip`
- Bytes: 1954810
- SHA256: `6dc55ad104bba9df8cbd7934aecd9292c5de569ead2783fef828db0aa5058f82`
- Git blob: `72099c0fce5a995e86af058829140878582586e3`
- Members: 152 regular files; uncompressed bytes: 7675202.
- `riff/`: 46 files. `res14/`: 106 files (103 manifest-listed originals plus three receipt files).

`manifest.json` pins every archive member by its actual byte count, SHA256 and Git blob, and independently lists all 14 qualified runtime/test postimages. ZIP CRC, exact unique safe names, NFC/casefold uniqueness, decompressed bytes, and unchanged local originals were verified. No working source copies, temporary test directories, or private owner evidence are included.

## RIFF finite data extent — separate 70-case qualification

The complete existing `tests/audio/test_media_conversion.py` ran twice with unchanged strict driver `31dc0af937c946d2cca84ba129e4897b1713968d`, Python 3.12.16 and real FFmpeg/ffprobe 7.1.5-0+deb13u1. Baseline: **57 PASS / 13 FAIL / 0 ERROR / 0 SKIP**. Fixed: **70 PASS / 0 adverse**. The same 70 ordered unique IDs comprise all 50 prior cases plus 20 additions. All 50 prior cases passed in both phases.

Both actual service cases (`test_finite_wave_data_extent_prevents_lossy_publication[mp3]` and `[m4a]`) demonstrate the baseline publication: a WAVE header declared 32,768 frames at 16 kHz (2.048 seconds), while physical data contained 16,384 frames (1.024 seconds). The real service published 49,152 frames at 48 kHz (1.024 seconds) and a completed receipt. Fixed code rejects the truncated data, publishes no output, clears work directories and leases, and leaves original bytes unchanged. The qualified test postimage includes its passive JUnit observations; substituting the donor test would discard the exact qualified evidence.

- Receipt: `riff/review.json`, SHA256 `04c0e080a64dd62b09ab9ee40c708117355015506500d5b470eea9070696caa2`.
- Independent review: `riff/root-independent-review.json`.
- Patch: `riff/receiver.patch`; full originals under `riff/evidence/`.
- Runtime blob: `68063fc4900c4eceb2e07902cd2f269ea5035791`.
- Qualified test blob: `4293730423d58e0389ffed6b49edb6d942150adb`.

This is actual current production-service qualification, separate from the author's earlier function projection. No author remote run/artifact was captured for it.

## RES14 boundaries — separate 309-case qualification

Nine complete Linux source modules retain the same **309 unique IDs, with order preserved within each module**: baseline **260 PASS / 49 FAIL / 0 ERROR / 0 SKIP**, fixed **309 PASS / 0 adverse**. Original cohort commands, inputs, logs, XML and preparation incidents remain in the packet. These are retained separate cohort executions, not a new combined run.

The 12-path receiver contains six runtime and six test postimages. It preserves current schema deadline/content-cancellation behavior and the required existing test prefixes. The manifest identifies each exact postimage and preimage. Baseline failures are individually classified; in particular, seven absent-new-wrapper failures establish baseline API absence and are **not** claimed as private-data leakage reproductions.

- Receipt: `res14/qualification-review.json`, SHA256 `3d0cd06a2ff1c06c8073d3b89c838c8e20fa3476a8af63c6d854876db4bd9707`.
- Independent review: `res14/root-independent-review.json`.
- Patch: `res14/candidate.patch`, Git blob `9b6fe45f262d66eba59877bd85453b121efa9216`.
- Original 103-file map: `res14/receipt-file-manifest.json`; all its byte/hash/blob identities were verified before packaging.
- Additional retained receipts: `res14/READY.json`, the file map itself, and the independent review.

## Scope

The 70-case and 309-case results are **two separate qualifications**. No combined execution is claimed. Packaging ran no tests, models, collection, owner, installer or native UI qualification; Windows/installed/native acceptance for these receivers remains **NOT_RUN**. This packet is ready for the existing coordinated receiving process. It creates no current release hold and contains no Git or remote mutation.

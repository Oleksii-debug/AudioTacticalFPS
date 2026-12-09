# Plan 6: actual 2 GiB original-source acceptance

09 December 2026. **DONE for the measured large-source profile, with scoped
compatibility to receiver `04d6c086d7e89303dc4a9e94f87081fcce983e20`.**
This is acceptance of existing execution. No new import, CI, application build
or installation was performed for this review.

## Primary execution recovered

The original [798 admission failure](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46016847823/job/140566043286)
is retained. Its ordinary 16 GiB resource policy refused the requested disk
reservation before the owned import. Its 49 passing contracts did not qualify
a completed large import or restoration.

The corrected harness later passed both actual 2048 MiB TXT / 2048 MiB PDF
jobs in [run 47649091918](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47649091918),
source `2dce22bb4428ac0a837503a45967532296d5cd2c`:

| Platform | Primary job | Original ZIP | Exact artifact SHA-256 |
|---|---|---|---|
| Windows 2022 | [146080770469](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47649091918/job/146080770469) | 15988363112; 5,875 bytes | `5a1fbce7927c887f2d8f9f3b21fc90942b965caceb3f1d6502a1ac32443887bf` |
| Ubuntu 24.04 | [146080770501](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47649091918/job/146080770501) | 15987758437; 5,881 bytes | `d1f6fa7f4d92ff23694478e2facbc9c94a6b00ec67bd2a1c7abf1d264815c89f` |

Both complete primary logs were read. Both small original ZIPs were downloaded
and their bytes matched the original upload digests. Their `tested-commit.txt`
values exactly match the qualified SHA. The two unchanged original reports are
retained as [Windows JSON](large-source-windows-original.json) and
[Linux JSON](large-source-linux-original.json). No large original fixture was
downloaded or created locally.

The installed identity checks covered all **489 declared Python files**.
Each platform executed four strict source modules: 29 large-profile, 17 typed
backup, 62 pending-backup and 5 real small-fixture cases, **113 PASS, no fail or
skip**. These overlap across platforms and are not 226 distinct cases.

## Measured result

Both reports contain actual `PASS` for TXT and PDF:

| Recorded quantity | Exact result |
|---|---:|
| Physically written TXT original | 2,147,503,730 bytes |
| TXT source fragments / last ordinal | 42,771 |
| Published catalog SQLite file | 4,338,282,496 bytes |
| Import journal SQLite file | 4,322,529,280 bytes |
| Physically written PDF original | 2,147,484,503 bytes |
| PDF physical pages | 1 |
| Capacity / manifest / pending component | `large-source-v1` / 6 / 4 |

The TXT SHA-256 is
`8436120da78135f5fcca354a3d2eb6279b17ebd047dea76a1fb8f3b0c8d2360c`.
The PDF SHA-256 is
`6d0488a95a850c0d3784cbe10f9539903587eddd8c5fcbba3549f5f366480791`.

The ordinary application services cancelled a running owned TXT worker after
at least two durable checkpoints, required no partial publication, saved and
verified a pending backup, deleted the external original, restored to a new
library, and resumed in a fresh isolated worker. The exact selected resource
policy survived restoration. The completed library then passed complete backup,
verification, original-library removal and a fresh restore/reopen. Late source
selection beyond 10,000, its source anchor and exact verified TXT quotation
were checked. PDF used the actual file-backed parsers, explicit independent
review, full original checksum and restored verified quotation.

TXT resume measured 131.188 s on Windows and 114.274345 s on Linux. Complete
backup / verification / restore measured 275.391 / 294.500 / 246.219 s on Windows
and 218.649190 / 141.896517 / 193.051864 s on Linux. These are historical runner
measurements, not a fresh current-receiver performance result.

## Receiver compatibility decision

[The exact identity ledger](large-source-review.json) records **24 unchanged
blobs and 10 unchanged method/helper ASTs** against receiver `04d6c086...`.
The harness, large source profiles, streamed TXT, owned worker/process family,
file-backed PDF, retained assets, capacity definitions, resource broker/policy,
Reading Desk, source capture, dependencies and three frozen suites are exact.
The harness blob remains `087e0bb24d6de6c1034a1aef3fd411ae823cad4e`.
`LibraryApp.import_file`, `resume_import`, `backup`, `open_existing_library` and
`document_request` are unchanged.

The whole `audio.jobs` module is not identical. Its five shared file helpers
used by this backup path are identical. Changed audio project/cache operations
do not execute for this authored library, which has no audio projects.

The reviewed library/pending-backup delta adds final Stop and file-identity
settlement plus bounded directory inventory/cleanup. It does not change large
capacity names, typed v6/v4 manifests, SQLite snapshot size rules or original
copy/hash loops. The quiescent, stable fixture satisfies the same exact
inventory. Existing qualified guard gates [48220430865](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48220430865),
[48243080568](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48243080568)
and [48251864249](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48251864249)
remain separately scoped evidence; no new whole-head execution is claimed.

Persisted printed-label authority changes preserve valid logical TXT locators
and the fixture's reviewed PDF text without inventing printed pages. The
single-file literal scenario does not use directory scan cursors, semantic
question fallback or manual OCR rotation. Default PDF configuration fields
remain the same. Audio GPU/disk changes do not alter document admission.

Receiver `2c9e5140...` changes assistant backup callers, not the public
`LibraryApp.backup` / `large-source-v1` implementation invoked here. Its
`native_file_metadata.py` is again byte-identical to the qualified source.
The separate Zotero CSL-year string correction is outside this import,
source-verification and restoration path. The `03de044bc...` to `ee72e924...`
Zotero revision changes no production source bytes.

**Decision:** retain the exact historical measured profile and carry that
scope to the reviewed receiver. A new 2 GiB execution is unnecessary for these
unchanged size/streaming/profile contracts. This does not certify every product
feature or a newly installed package.

## Resource bounds and limitations

The successful lane required at least **27,917,287,424 free bytes (26 GiB)**
before fixture creation. Its TXT library selected disk policy 27,917,528,408
bytes; the production default remained 16 GiB. Memory policy was 4 GiB, which
is an allowance and **not measured peak RSS**. Peak RAM/VRAM remain
`NOT_MEASURED`. The owned worker allowance was 7,200 s and the workflow cap
180 minutes. Actual stages used finite sequential private directories.

The PDF is a painted page plus an unused stream, establishing large-original
handling. Multi-page scanned PDF/OCR quality remains separate. Only these
recorded bytes and fragment count are measured; the 4 GiB admission cap is not
a measured success. This checkpoint does not accept physical keyboard, manual
NVDA, final build/install or the whole Plan 6 by itself.

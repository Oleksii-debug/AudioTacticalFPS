# Read-only recovery of the completed Hy-MT2 native archive

## Fixed input and original failure

This unreferenced collector is prepared on evidence proof `eaad23877c2dc932465e1a39062563011c95f10b` (tree `091df26746b5c066a6a4e9410e30a020a077db7d`). It does not rerun the model, change the native qualification, change application source, or alter the original failed outcome.

The sole source attempt is public run **47293349714**, attempt **1**, control **6fb8af710ecdabc6e604a0e719066c3c822d70cc**, branch `verification/res09-hymt2-eos-native-20261204`. It must still have the exact successful Linux job **144906819872** and failed Windows job **144906820205**. The source product is **aa5d285e56c910d31f5a6d95098b0b769b3f4901**, tree **b81627d78d6cb4d10e917706eb80e1370af5ec5b**, application source tree **1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c**.

The sole artifact is **15822592001**, named `res09-hymt2-windows-6fb8af710ecdabc6e604a0e719066c3c822d70cc-1`, **3,395,120 bytes**, SHA-256 **ae347d10ced08286e963d953d9510a959e625c8ecb498f045778ee9094051798**. The original upload step reported exactly **1,029 files**. The already preserved outer failure is `Owned process log exceeded its byte allowance.` Its later output-retention failures remain original notes; its inner protocol/quality outcome is still unreviewed.

## Reused boundary and deliberate adaptations

The implementation reuses the source identity, fixed GET-only API/redirect handling, complete CRC-to-EOF reads, bounded framing, shard planning and source-fixture pattern from reviewed collector **0d1425f19df3db9efc3416898326f040ddfdb06a**, originally `scripts/read_current_product_nvda_originals.py` (**1160e8797bbf38a15d4ce3ce1eccac397d69b74d**) and its complete twenty-contract module (**2e97d7ff942bd82bcdba0d75d3fe0ca9b682a504**).

The concrete adaptations are the exact Hy run/two-job/artifact bindings, Hy upload path selection, authentic source/outer-original pins, the complete archive itself as a transfer, and a single per-member manifest table. Every ordinary member gets its length, SHA-256 and verified CRC in that table. Each selected row also carries its transfer position and chunk count, so the manifest does not duplicate 1,029 path/hash records merely to plan output.

The old collector's at-most-512 entry policy cannot admit this authenticated 1,029-file upload. Root explicitly authorized **exactly 1,029 ordinary files for this artifact**. Missing or additional entries, directories, symlinks, encrypted members, case collisions, ambiguous names, unsupported compression or a nonordinary mode are refused before reading any member payload. This is an exact artifact-specific count, not a general increased entry allowance.

The existing **128 MiB expanded**, **32 MiB individual member**, **64 MiB selected originals**, **512 KiB metadata**, **16 KiB frame**, **6 KiB raw chunk**, **128 chunks per shard**, **128 maximum shards**, **240-second collection deadline**, and **five-minute per-job** bounds remain. The 64 MiB selected allowance now also includes the whole original archive. An actual overflow will fail visibly; no automatic bound increase is available. The producer's ordinary **4 MiB MAX_LOG** and all native model/request/readiness/probe/thread/output limits remain unchanged.

## Whole archive, original members and authority

The entire authenticated ZIP is transferred verbatim as `artifact.zip`. Every member is CRC-checked to EOF and independently hashed in memory. No member is extracted to disk, imported, executed, or installed. The fixed producer's JSON/log/text and seventeen named original metadata/notices paths are selected for separate byte-preserving transfer. Other ordinary members, if any, remain in the complete inventory and whole ZIP; they are not separately executed or interpreted.

All **twenty-six** source/outer files already reconstructed from the exact Windows primary must match their original lengths and SHA-256 values. This establishes the original archive path rooting and preserves the exact outer `FAIL`; the collector does not construct a substitute result. Present metadata/notices must match the fixed source-lock hashes, while an absent optional original is explicitly labelled `ABSENT`. No absent file is synthesized.

The collector does not promote an inner receipt's status into protocol or linguistic acceptance. Its manifest always records `native_acceptance: NOT_READMITTED_BY_COLLECTOR` and `quality_acceptance: NOT_ACCEPTED`. The outer report's `model_inference: NOT_RUN` remains an outer state field, not an inference about what its inner process performed. Later independent review must assess actual recovered original output, native process/family receipts, all 96 cases and semantic quality.

## Source gate and output transport

The workflow first compiles both complete collector Python files and runs **all twenty complete inert methods**, with zero failures, errors or skips required. These tests use the actual retained source/outer originals as byte-pinned fixtures; their only artificial archive additions are finite JSON/text/opaque bytes. They exercise exact 1,029-file admission, missing/additional/nonordinary cases, corrupt unselected CRC, all unchanged byte caps, both actual job conclusions, changed source/metadata/outer status, full multishard reconstruction including the original ZIP and empty/BOM/Unicode bytes, GET-only credentials/redirect boundaries, source cleanliness, and the real bounded main/shard-plan lifecycle.

The inspect job reads original run, attempt-specific jobs and artifact metadata before and after the download, verifies clean collector source before and after, and emits the complete manifest/API observations in bounded frames. It then writes only a bounded integer shard plan to the runner's existing GitHub output file. Each dependent shard repeats all fixed reads, archive admission and source checks, then emits at most 128 raw chunks. All output is original log framing, without a new artifact upload or ordinary child stdout aggregation. Each shard is bound to the exact manifest SHA-256 and original artifact identity.

The proposed sole fresh branch is `verification/res09-hymt2-eos-originals-20261204`. The new workflow has only `contents: read` and `actions: read`. Its only external operations are fixed GitHub GETs and the one token-free signed artifact redirect. All **65 inherited workflows** are exact base-tree blobs; their retained raw event blocks and hashes have been rechecked. None matches this literal branch and none supplies a matching downstream listener. No PR is planned.

## Status

Source tests: **NOT_RUN**. Artifact recovery: **NOT_RUN**. Native/model/app operations: **NOT_RUN**. Publication: **NOT_DONE**. This preparation is for root source/trigger review before any collector reference is created.

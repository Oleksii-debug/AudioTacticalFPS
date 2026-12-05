# Obsolete managed-update 8d retirement: original evidence

This packet records one operational retirement. The original managed-update workflow remains **COMPLETED/CANCELLED**. This archive does not claim workflow SUCCESS, product PASS, or interruption of the qualifier.

## Exact scope

- Claim: [PR 2227 comment 7447019238](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7447019238).
- Terminal report: [comment 7447091704](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7447091704).
- Target: run `47568628271`, job `145826085101`, source `8d1124216ecfb96573079af31c3c73238cb4a690`.
- Retirement: commit `9bd782c269494fbec4e7627973605437845659e8`, run `47578940816`, job `145858745030`.
- Exact concurrency group: `carr-managed-update-Oleksii-debug/AudioTacticalFPS-8d1124216ecfb96573079af31c3c73238cb4a690`.

The operational workflow selects that group only for its first attempt of the first run on the initial creation push of `ops/retire-obsolete-managed-8d-20261205-9e5c`. Other events use an inert per-run group and do not request cancellation. It grants no token permissions and its sole job is unconditionally skipped. The exact proposal and both workflow sources are retained.

## Preserved race and terminal fields

The fresh preactivation job response showed step 11, the installed V5-to-V6 migration qualifier, in progress. The terminal response instead records that step as SUCCESS at `2026-12-05T22:48:26Z`, followed by the artifact-upload step as SUCCESS at `22:48:27Z`. Retirement run creation is recorded at `22:48:29Z`; the original job and run report cancellation completion/update at `22:48:38Z`. All original step and run fields remain unchanged.

These records do not support saying that the qualifier was interrupted. They also do not turn the original cancelled workflow into a successful workflow. The retirement itself is COMPLETED/SKIPPED, with no assigned runner and zero steps. Its inconsistent skipped-job timestamp ordering is preserved without inventing an execution duration.

The before/after records for current managed-update run `47578125010`, current integrated Windows run `47578124931`, and the final-source reference are each byte-identical. They preserve current source `aaccdd5f63ea6331143737bdf7e7168035bfd9b9`, managed-update PENDING and integrated Windows QUEUED at those observations. No current-source, owner, consumer, other target, or operational reference is changed by archiving this packet.

## Original artifact and response integrity

`managed-update-8d112421-original.zip` is the original artifact `15957157788`, downloaded once before this archival task: **206,272 bytes**, SHA-256 `99a4190e356e232867c1d11dfd34bf0d10e5e382b6eb212d286652afa0cd8ad3`. It is preserved byte for byte, without reconstruction or a new artifact download. The existing member manifest retains all 66 CRC-clean members.

`response-manifest.json` preserves the lengths, SHA-256 values and original kinds of the twenty exact text bodies/source files and the original ZIP. The response bodies, source ancestry, head inventories, run/job/artifact metadata and prepared workflow are not reformatted. `artifact-member-manifest.json` and the adjacent original `proposal.json` are also retained unchanged.

The evidence commit has sole parent `9bd782c269494fbec4e7627973605437845659e8` and is published only on a separate evidence branch. No tests, new PR, source/control change, new cancellation target, or operational-branch activation is part of this archive.

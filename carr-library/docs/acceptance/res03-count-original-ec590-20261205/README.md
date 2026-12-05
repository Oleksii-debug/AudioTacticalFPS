# RES03 exact publication-boundary count correction

Code donor: `1d1a4398c649caa89f3ded81fa8e0bd11ca76c48`, sole parent
`ec5903c2f8613d1c1b4c3f55ad05784ec645731f`, tree
`c2b37f6691e37bb495683a735c99d62e09c9fb7c`.

Only `.github/workflows/res03-source-audio.yml` changes: the publication-boundary
XML count equality is corrected from 20 to the actual 28. All product and test
bytes, whole-module invocation, zero-adverse checks, timeouts and event conditions
remain unchanged. The entire remote workflow postimage was read back:
23,310 bytes, blob `b2d4dd0ce56dc92fe718f32c01f66a6c23bea107`, SHA256
`f2964e979cac92312fbbd60956137a78e3aee767beffabcacb896f630bbc4dac`.

## Original outcome and bounded proof

Original Ubuntu source-only run
[47526149176/job145693026994](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47526149176/job/145693026994)
remains **FAILURE**. The complete publication-boundary module passed all 28 cases;
its later workflow postcondition still expected 20. The unchanged original XML has
28 unique cases, zero failures, errors or skips, and exactly the complete module
node set in final source `2eddc3e96118b06758ee24a91d76ed70565a289e`'s original
317-module/12,686-node collection. That module's blob is
`6eb1cd58e81d75f111d414017fee8413fcef2297` at both source and owner.

The original embedded Python postcondition was executed against the retained
original XML and reproduced its assertion failure. The corrected embedded
postcondition was then executed against the same XML and passed. This is actual
receipt-validator execution; no product suite was rerun and no new native or
Windows acceptance is claimed. Independent root and peer reviews accepted the
exact one-line change and retained all adverse-result guards.

## Original evidence

`res03-count-original-evidence.tar.xz` has 11 members, 56,796 bytes, SHA256
`3e5b8ae2a6a9b778d077ae2ea8d9c7a94cfc8adf67bdb53c1362596fa2041a5d`.
It preserves the original 46-member artifact ZIP and full failed job log, their
precise failure receipt, all 28 original node IDs, original and corrected complete
workflow postimages, actual guard-replay proof, both independent reviews and
remote publication readback. Each member was compared to its source bytes after
archive creation. `manifest.json` binds every member's size and SHA256.

Original artifact `15935322516`: 35,317 bytes, SHA256
`214bda4341325f947a6c9ada5138d0726d6d7efd791a346294ff90e9de9a62e5`.
Original decoded job log: 153,844 bytes, SHA256
`64f7e7d77bb1a3f6827ede8e87f0b4ea14f6b371df42a2e22b34f9ff39500359`.
Original XML: 4,614 bytes, SHA256
`62744cf6405a11ea5cb442e06a9b5c8960daf9a83345c5fb195303a1da431cb7`.

## Qualification route and limits

Inactive code branch: `docs/res03-publication-count-ec590-20261205`.
The existing unchanged `workflow_dispatch` route permits qualification of that
exact branch. Its push trigger selects only `resonance/cloud-handoff`; publishing
the inactive branch does not start a workflow. This lane's tools expose rerun
operations but no dispatch operation, so the existing coordinating owner decides
the required follow-up under the original policy. No run was started by this lane.

This documentation-only evidence child is not the code qualification candidate.
Canonical PR, source, owner and consumer refs remain untouched. The active final
owner run and all other original sibling results retain their own identities.

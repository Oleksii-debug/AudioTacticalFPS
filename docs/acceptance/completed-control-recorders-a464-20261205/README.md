# Completed cleanup recorders: finite six-run closeout

The single approved operation closed the remaining recorder workload from exactly six already-finished cleanup operations. Direct original run/job readback found **five recorder runs cancelled and one natural SUCCESS preserved**. All six new helper runs and their sole jobs were **SKIPPED**, with no assigned runner and zero steps.

## Actual result

| Original recorder run | Result | Final job outcomes |
| --- | --- | --- |
| 47577755575 (18-target operation) | cancelled | 2 SUCCESS, 16 CANCELLED |
| 47578739016 (8-target operation) | cancelled | 6 SUCCESS, 2 CANCELLED |
| 47579408306 (5-target operation) | cancelled | 1 SUCCESS, 4 CANCELLED |
| 47580566466 (4-target operation) | natural SUCCESS | 4 SUCCESS |
| 47581528836 (old native94 operation) | cancelled | 1 CANCELLED |
| 47582268691 (final 2-target operation) | cancelled | 2 CANCELLED |

Across the 38 original recorder jobs, final outcomes are **13 SUCCESS / 25 CANCELLED**. Final admission had 9 SUCCESS / 3 CANCELLED / 26 queued. All 12 already-completed siblings retained their status, conclusion, completion timestamp, runner and step records. Of the 26 queued jobs, **22 were cancelled with runner ID 0 and zero steps**; four naturally completed SUCCESS during the observation gap.

The original product-run cancellations had already been accepted and retained before this operation. This packet closes their redundant recorder workload. It supplies no product PASS claim.

## Exact operation and the observed race

Activation commit **0fc43f6d2570116cdfab6aecb4e5630cd18849eb** is the sole child of selected source **f9217cfcffeeb334183ad1d571b83bb01010f947**, with exactly six added workflow files and no existing-file changes. Branch **ops/resonance-retire-completed-controls-a464-20261205** was absent before its one creation. Invocation began at **2026-12-05 23:53:33.461 UTC** and returned at 23:53:34.553 UTC.

Exactly six public group GETs each returned HTTP 200 and one expected recorder member. No query or activation was retried. Helpers address the original **workflow-level recorder groups**, with empty permissions, repository/push/exact-created-ref/attempt-1 guards, inert fallback and an always-skipped sole job. They contain no job matrix or product-group lease.

The operation was not atomic. Final metadata reads preceded activation by **53.565–53.965 seconds**; sole-group reads preceded it by **85.682–85.713 seconds**. Original timings are preserved in activation.json. Four queued record jobs finished during that gap. In particular, run **47580566466** completed SUCCESS at **23:53:25 UTC**, before branch creation, and remained SUCCESS. Its included helper skipped without a runner. The other five runs reached CANCELLED; their run metadata updates are 23:53:37 UTC, with the last aggregate updated at 23:53:46 UTC. No six-cancellation or race-free claim is made.

Original run/job readbacks were completed by **23:54:04 UTC**; all six skipped helper jobs were independently read by **23:54:46 UTC**. The protected source remained f921; the owner branch readback remained c362 at that observation; current f921 CARR **47583231101** and all three jobs remained queued, unassigned and without steps. No product/current-source/owner/consumer ref or existing control changed. Any later legitimate f921 successor owner remains outside these six exact recorder groups.

## Packet

- originals.zip retains the original preparation, public membership, immediate admission and outcome JSON response bytes, immutable original workflow contents, exact six helper files, root-authorization record, proposal, activation timing and inactive identity readback.
- manifest.json binds every archive member by byte length, SHA-256 and Git blob hash, and binds the ZIP itself.
- closeout.json records all target transitions, completed-sibling comparisons, six helper job identities and protected observations.
- archive-verification.json records full ZIP CRC and per-member byte/hash verification.

This scope is complete. There is no second activation, rerun, replacement target or wider cleanup operation in this packet.


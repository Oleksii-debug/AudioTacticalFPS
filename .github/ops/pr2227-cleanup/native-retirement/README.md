# DONE — finite obsolete PR 2227 queue retirement

This packet closes the A206 operation that retired exactly 29 obsolete workflow runs. It is an operations receipt, not product acceptance or a Windows build result.

## Executed operation

- Commit: `cccae1d521b8abb98d084e3380d06c7b996f6120`; sole parent: `2e6694b232e1b57956ac20abe5fe5cdf9120d84b`.
- Branch: `ops/resonance-pr2227-superseded-groups-a206-20261205`.
- Actual mutation: exactly 29 added scheduler-only workflow files. Every published blob matched the independently reviewed candidate. Product source, product workflows and owner refs were unchanged by this operation.
- Final preflight observed 29 eligible runs / 77 queued jobs, with no assigned runner or recorded step, at 22:50:47–50 UTC on 2026-12-05.
- Activation: 22:52:39 UTC. First primary outcome read: 22:52:55–58 UTC.
- Outcome: all 29 targets completed/cancelled; all 29 helpers completed/skipped. Do not retry this completed operation.

Both concurrency-group selection and cancellation are guarded by exact repository, event, branch, all-zero creation preimage, first attempt and first workflow run number. Later pushes and reruns select a unique inactive group. The raw candidate and published comparison are preserved in the archive.

## Actual terminal execution and the observed race

All 77 target jobs ended CANCELLED. Seventy-four had `runner_id=0` and no recorded steps. Three were assigned runners after the last preflight and before cancellation:

| Target run | Job | Original job started_at (UTC) |
|---|---|---|
| 47568921828 | 145826986155 | 22:51:38 |
| 47570017146 | 145830459730 | 22:52:31 |
| 47570017155 | 145830459969 | 22:51:33 |

Preflight and GitHub scheduling were not atomic; the race occurred. No claim is made that every target remained unstarted. All 29 helper jobs were SKIPPED, with null runner IDs and no recorded steps.

Original logs and available artifacts for the three started jobs are preserved by the CI reviewer. The Reader run was cancelled during checkout; its subsequent always-run evidence step failed because the checkout working directory did not exist. No product test had run there. Publication was cancelled during dependency installation. The RES07 run contains successful early steps but is CANCELLED and incomplete. These originals do not establish a product PASS, and no product failure before cancellation was identified in the captured logs.

The 23 explicitly protected run IDs are disjoint from all targets. Fresh protected-run readback found 22 still queued; run 47571765718 had already been cancelled at 21:35:22 UTC, before this action. Current corrected product source `aaccdd5f63ea6331143737bdf7e7168035bfd9b9`, later activated owner `c36269a6d02db726fda0b03150ab6b9961c232fd`, and their actual execution receipts remain separate product-delivery evidence.

## Complete original record

`manifest.json` identifies every archive member by relative path, byte count and SHA-256, and binds `originals.tar.gz` by its own size and SHA-256. The builder reads every member back and compares it byte for byte with its source. The packet preserves the namespace membership audit, exact workflow blobs, initial and final observations, one-time helper bytes, GitHub publication comparison, activation, outcomes, terminal jobs, protected runs, original logs/artifacts and independent review.

The raw activated manifest intentionally retains the preparation template's historical status strings. Current state comes from the separate activation/outcome/terminal records; the independent coherence review explicitly supersedes those stale labels without rewriting the original artifact.

Only one duplicate directory was omitted: all 165 files in `native-group-review/inherited-run-snapshot` were independently verified byte-identical to retained `native-live-snapshot`. The deduplication receipt remains in the archive. Encoded intermediates, Python caches and the archive output itself are excluded. All other selected records are preserved.

Independent review verdict: `COHERENT_EXECUTED_29_WITH_CONFIRMED_NONATOMIC_RACE`; review JSON SHA-256 `0cf4ba28c073546ee99956a7fb87a06426580612643790854786d8f39af32c5a`.

The earlier API cleanup worker never executed and was retired separately. Its immutable original packet remains at parent evidence commit `39154db6ab88ba669f2ed32a2c24d227d98a55f9`. This packet adds no producer, collector, runtime test or release gate. The operations branch remains untouched; publication uses only the existing inactive evidence branch.

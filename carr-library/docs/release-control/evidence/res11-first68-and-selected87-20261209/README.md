# First68 answer failure and selected87 development evidence

This bundle preserves two first executions and their completed independent reviews. It does not mark Plan 6, Plan 7, model quality, latency, or release acceptance as DONE.

## Exact executions

| Scope | Source | Run / job | Original artifact | Outcome |
| --- | --- | --- | --- | --- |
| First68 source-grounded answers | [68fa7bfe2dccc349f7dd716a4804c95317f804a2](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/68fa7bfe2dccc349f7dd716a4804c95317f804a2) | [48346277655 / 148454131335](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48346277655/job/148454131335) | [16309090323](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48346277655/artifacts/16309090323) | FAIL: quality defects and incomplete execution |
| Selected87 development observation | [87db720a2f28e6bc245813608f9ad3bb3e1a7cec](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/87db720a2f28e6bc245813608f9ad3bb3e1a7cec) | [48350811366 / 148470521258](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48350811366/job/148470521258) | [16308493388](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48350811366/artifacts/16308493388) | Collection complete; development arithmetic verified; qualification NOT_DECIDED |

The repository copies below preserve the original ZIP bytes independently of Actions artifact expiry.

| Original ZIP | Bytes | Members | SHA256 |
| --- | ---: | ---: | --- |
| [First68 original](first68-answer/original.zip) | 451617 | 475 | `13a6f4ae63951298da15a8abf4a975d956d1b93b94d5e5f5c951475a90312e2e` |
| [Selected87 original](selected-development-first87/original.zip) | 203985 | 18 | `30f7bc2550f8d0b640e8a164defbaa896ce58abcb8e9450c05d3d5385000c3ed` |

Original [first68 archive review](first68-answer/archive-review.json) and [selected87 archive review](selected-development-first87/archive-review.json) retain the CRC verdict and every member hash. No original ZIP, response, fixture, policy, source, or existing review was edited during assembly.

## First68: exact partial result and semantic failures

[Concise review](first68-answer/first40-review-summary.json), [complete per-claim review](first68-answer/independent-claim-review.json), [raw/source bindings](first68-answer/source-binding-and-response-inventory.json), and [pre-output obligations](first68-answer/pre-output-obligations.json) are preserved together with the [primary aggregate result](first68-answer/actual-result.json).

The intended workload was 40 cases. It made 35 requests and retained 34 responses: **30 independently acceptable responses, four quality failures, one request without a response, and five zero-call cases**. The first 20 regressions pass; v3 is 9/10; the four returned v4 responses are 1/4. The intended 40-case qualification remains FAIL.

The four completed-response failures are:

- V3 manuscript-language case: a truthful absence statement was emitted as an answer instead of the required abstention.
- V4 repair-cost case: the same wrong answer/abstention branch.
- V4 occupancy case: a true statement about 18 stools answered a different question about permitted occupancy. It does not literally assert that 18 visitors are permitted.
- V4 edition comparison: the response incorrectly attributes a 9–15 month range to the 2021 edition and loses the separate 2026 → 15-month relation. Actual sources state 2021 → 9 months and 2026 → 15 months, each after the last entry.

All 37 generated claim texts and 11 abstention reasons were reviewed. All 54 **prepared source anchors** match their frozen text/hash/edition/workspace bindings. That is an anchor count, not a separately asserted unique-file count. All 34 raw status/reason/claim sets agree with saved drafts and primary mapped claims. The 34 completed responses use their requested languages: 15 English and 19 Ukrainian.

V4 case 05 has one request and no response; cases 06–10 have no request. The driver reports 1621.6615 seconds against its original shared 1620-second schedule, followed by a secondary missing-request-file audit error for a zero-call case. Missing responses are not successful abstentions. The [immutable runtime comparison](first68-answer/first215-vs-first68-runtime.json) distinguishes original server/model identities, observed CPU backend and throughput; it does not claim that hardware alone caused the difference.

The mineral summary now preserves **only when** plus both required fields; the archive summary includes the control instrument; the costume summary retains its daylight restriction. The caption case passes with a recorded precision observation for not explicitly repeating “including spaces”: it retains correct character units, maxima, editions and individual sources, without asserting a different counting convention. No new exact-word gate is introduced.

The [acceptance policy](first68-answer/acceptance-policy.json) remains SHA256 `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc`. No output was repaired, retried or replaced. See the [first-result coordination record](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3668#issuecomment-7558845935) and [final four-failure clarification](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3668#issuecomment-7559004975).

## Selected87: development collection and arithmetic only

The [features](selected-development-first87/files/features.json), [projection](selected-development-first87/files/projection.json), [frozen protocol](selected-development-first87/files/frozen-protocol.json), [root completeness review](selected-development-first87/root-completeness-review.json), [selection](selected-development-first87/selection.json), [independent review](selected-development-independent87/independent-review.json), and [complete independently recomputed matrix](selected-development-independent87/recomputed-grid-and-decisions.json) are preserved.

All 384 scopes completed: 36 positives, 192 original-negative scopes and 156 wrong-edition scopes. Each language has 12/64/52 respectively. The actual corpus has one source window per scope; 95 windows have observed coverage and 289 are below the original .25 hit floor. One approved model instance was used.

The fixed 140-cell development grid selects query floor **.30**, coverage floor **.20**, with hit floor **.25**. It retains 36/36 positive scopes and admits 46/348 negative scopes, about **13.218%**. That is above the unchanged 10% reference; this is not an independent acceptance pass or production activation. The independent Decimal/set-arithmetic review matches all 140 cells and 53,760 scope decisions, including the original tie-break. Instrumented collection time is not ordinary product p95 latency.

The original global production profile is unchanged. The frozen protocol retains actual uninstrumented scoped replay, unchanged global regressions and fresh independent qualification as later requirements. This bundle neither runs those steps nor claims they passed.

The full before/after inventory contains 1,095 files. The root and independent reviews record 1,094 raw Git matches and exactly one explained Windows CRLF representation of the workflow; runtime, observer and protocol identities were not normalized. Firewall program/rule sets match despite enumeration order, and owned cleanup passed. Native egress attempt measurement remains NOT_MEASURED.

The [original arithmetic script](selected-development-independent87/recompute.py) is unchanged and was not executed during bundle assembly. Its historical relative paths expect the adjacent `selected-development-first87` directory and a sibling Git checkout named `selected-scope-development` containing source `87db720a`. All 18 original extracted diagnostic files are included. The [pre-inference source review](selected-development-independent87/pre-inference-source-review.json) and [existing 76-PASS source log](selected-development-independent87/pre-inference-source-contracts.log) remain source-only evidence.

## Earlier first failures remain retained

- [49ed first actual run 48316633074](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48316633074) failed required schema/language behavior; later outputs do not replace it.
- [7ac first 20-case run 48323526968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968) passed automatic checks but failed independent summary fidelity. The unchanged-prompt [96 run 48327852541](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48327852541) did not erase that failure.
- [215 first 30-case run 48333768624](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333768624) remains **23/30 independent PASS, overall FAIL**. Its original 24/30 review was corrected additively for lost conditional force. The exact [correction addendum](first68-answer/first215-corrected-review.json) is preserved here, SHA256 `9ad11d4c743d6c01202d3aec097dd2087ce1beb52bde4174f263aacd792c57f3`.

This bundle adds first68 and selected87 originals; it does not replace the earlier evidence archives or reinterpret their failures.

## Publication and content verification

[PUBLICATION_INDEX.json](PUBLICATION_INDEX.json) maps every preserved file to its exact byte count and SHA256, including its original local provenance. Relative links resolve within the eventual immutable evidence commit. For control-record links, replace `CONTROL_COMMIT_SHA` after publication:

`https://github.com/Oleksii-debug/AudioTacticalFPS/blob/CONTROL_COMMIT_SHA/carr-library/docs/release-control/evidence/res11-first68-and-selected87-20261209/README.md`

The reviewed existing publication line was `res11/plan6-evidence-20261209` at `abe060b2ef54c7203710cc89a7900cadb8cc8b0e`. Another owner announced an append of the same first68 originals; the publisher must reconcile the latest branch and reuse an exact existing blob or verified evidence location. No remote write was performed to assemble this local bundle.

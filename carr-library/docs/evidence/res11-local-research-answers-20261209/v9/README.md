# Nine-cohort wire/5 qualification protocol

This protocol binds reviewed inputs to a frozen production implementation. It
does not claim actual-model acceptance or close Plan6.

## Source and input identity

The immutable production freeze is
`08ad533980160e59114da94d811b9690c816f7e4`, full tree
`04bcd937c52624a4229497ba7cad0e37fb7d0bc0`, with production `src` tree
`68c295841c2117736b6ea622c5084ca2c64ed119`. This protocol changes no production
source, dependency, qualifier implementation, acceptance policy or prior corpus.

The active manifest is [campaign-v9.json](../campaign-v9.json), schema
`carr-local-research-campaign/4`. Its SHA-256 is
`a179c0ce289c7af03dd4bd752fc7ba39a8a0ef7fa7168b9c62b9ead3a19b1345`, pinned in
all three workflow callers. The runtime wire is `carr-research-draft/5`; stored
drafts remain `carr-research-draft/1`.

V1 through V8 are exposed regression cohorts. Their existing bytes and case
identities are preserved. V9 is the independently authored, post-freeze cohort;
its corpus SHA-256 is
`8903fe34bbf9bc3271da76ed5d7cd5dda86ae144900eaa8f2439175e5e8519ac`.
All nine distinct ten-case cohorts are mandatory.

The public freeze readback was at 23:10:16 UTC on 2026-12-09. Fresh-context
authoring began at 23:10:50, case content was finalized at 23:16:01, and the
format-only completion was at 23:16:48. Independent root label review ran from
23:17:40 through 23:21:13.502879. The original author and review files are
preserved byte-for-byte; their concrete facts were not used to modify product
source.

The new author-provenance schema is validated explicitly. Checks bind the
public commit, full tree, production tree, service and generic-policy hashes;
ordered timezone-aware freeze, authoring and review timestamps; no production
or prior-cohort inspection, copied factual examples, target-model calls or
repository mutations; exact author self-review label identities; the unchanged
canonical case-payload hash; and the independent review's exact input paths and
digests. The independent review verdict explicitly requires the remaining
source and native gates.

## Execution and audit

Both `source-contracts` and `native-entrypoint` must succeed before the Qwen
matrix can start. The aggregate receives and requires both original job results
as well as the matrix result. Preflight also requires the exact frozen `src`
tree, a clean tracked index/worktree, and run attempt 1.

The finite campaign allows at most 90 first requests and nine model-free
backup/restore receipts. Each of the nine jobs keeps the existing 3,600-second
qualifier, 3,630-second wrapper plus 30-second kill grace, 65-minute inference
step, 90-minute job limit and maximum parallelism of five. Model weights,
llama.cpp b6000 executable, CPU threads, sampling parameters, context, 600-second
per-request budget, 24,000-byte parsed output limit, eight-claim limit and both
1,536-token caps are unchanged. No retry or replacement path is added.

The offline auditor reconstructs the frozen selected-input request. That is
source-snapshot binding, not a new live database authentication. It retains
each original raw response digest and separates observed artifacts, physical
envelopes and validated drafts. A validated draft additionally requires:

1. A normal stop and the exact verified first request.
2. Parsing with the frozen `local_answers._parse` implementation.
3. Exact equality with the original source-bound `draft.json`, including status,
   prose, derived references, reason, selected input and operation/request IDs.
4. Reproduction of every original pure `qualifier.check_case` result except its
   overwritten outer operation status. The original outer result remains a
   separate mandatory check.

The auditor invokes no provider transport or evaluator run. Malformed, old-wire,
truncated and inconsistent first outputs remain failures with their raw hashes
preserved. Even a complete automatic result remains pending independent claim
review; none of these structural checks establishes semantic entailment.

## Preserved first d064 failure

Run `48418926564` remains FAIL: 80 first requests and response envelopes, 41
automatic passes, 73 saved/reopened drafts and eight backup/restores. Its full
original aggregate is retained beside the preservation receipt. One response
reached the existing 1,536-token cap and ended with `length`; it was not retried.

The immutable original evidence package is in control commit
`1c428fc503af80297e7919c2194ce17c1ef89155` at
`carr-library/docs/release-control/evidence/res11-first-answer-d064-20261209/first-originals.zip`.
Its 3,027,324 bytes retain SHA-256
`dca04aef41fad0867e9b377c1511fc958ee305be9e2d8ff4e516c4ee9bc1302d`.
The original wire/4 auditor remains immutable at the d064 commit.

Independent V2 review found 5/10 passing. The original V8 review recorded 4/10;
an additional independent completeness review corrected the final V8 result to
3/10. The initial review and original archive remain unchanged. The final review,
second review and explicit [correction](../first-d064-actual/review-correction.json)
are appended separately. No complete semantic pass count is inferred from this
partially reviewed historical campaign.

## Local validation and remaining qualification

The final complete required source gate passed **22/22 modules, 765 tests,
zero failures and zero skips**. This includes 136 protocol/audit tests and all
54 backup reading-state tests. The original full final log is retained
losslessly in `source-tests-final.txt.gz`; exact file hashes, every module count
and the command are in `protocol-validation.json`.

The earlier disk-admission failure was resolved by using a real `/dev/shm`
temporary filesystem with sufficient free capacity. No broker requirement,
timeout, test or source gate was relaxed. Earlier preparation logs are retained
separately and do not replace the final receipt.

Windows-native execution and the first actual 90-case campaign are not claimed
by this local source proof. The workflow retains those gates, the original
first-output preservation and the independent all-claim semantic review required
for acceptance. No model call or remote branch update was made while preparing
this protocol.

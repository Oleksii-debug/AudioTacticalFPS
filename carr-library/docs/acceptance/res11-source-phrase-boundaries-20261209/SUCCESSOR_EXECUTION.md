# Source-boundary successor: one actual qualification campaign

## Source and independently authored inputs

The immutable public production source is
`6030c98dddf6d07d7bf4343df255c0a8d13dbd9d`, read back at
2026-12-09 22:10:51 UTC. Its complete `carr-library/src` tree is
`f1643e06ee4598edecf9d0377942b76ee597a070`. This continuation changes only
proof/workflow files and adds the independently authored v5 fixtures. The model
job rejects any production-tree change, including an unrelated runtime change.

Independent v5 authoring began at 22:11:36 UTC, after the public source freeze.
The implementation lane received only registry identities and copied the four
files byte-for-byte; it did not inspect the new source facts, queries or labels.
The registry SHA256 is
`c86bbacb6c721ecb08e7772fb382be14e5b41353ba6340e17eef34aa2818861a`.
The exact three cohort hashes and the public source are bound in
`successor-protocol.json`. Independent label review precedes the model campaign;
independent execution review is still required after its actual results.

All v1, v2, v3-format2 and v4 inputs remain exposed regressions. Historical v4
report stems `independent-topic` and `independent-selected` are retained only for
compatibility and explicitly labelled `EXPOSED_V4_HISTORICAL_FILENAME_ONLY`.
The new report stems are `independent-v5-topic` and `independent-v5-selected`.
No old or new fixture, label, sidecar or acceptance threshold is rewritten.

## Exact384 comparison and preserved failure

The default `replay_selected_query_development.py` path still requires exact
agreement with all original P3 predictions. The explicit `--successor-protocol`
path requires the same 384 complete ordinary selected-source calls, original
input hashes, source/edition checks, model verification, full source inventory,
deadlines and cancellation behavior. It makes no diagnostic rank calls and uses
no score observer or numeric override.

Its separate schema `res11-selected-product-comparison/1` can report
`COMPARISON_COMPLETE` only after all those execution requirements succeed.
`historical_comparison.historical_equality` remains `FAIL` when any decision
differs. Every difference retains its original ordinal, source selection,
language, positive/negative role and old/new Boolean decision. Lost positive and
removed/added negative counts are explicit. Neither comparison completion nor a
historical equality match establishes semantic quality. Any exception, timeout,
incomplete scope, source/model drift or suppressed difference still fails.

The independent receipt auditor recomputes this comparison from all retained
rows. It cannot accept the successor schema through the default legacy path.
The original P3 predictions and all first failed b150 receipts remain unchanged.

## Mandatory execution order

The existing same-PR workflow runs 30 complete source modules on Linux and
Windows, then performs one native Windows model campaign. Before acquiring a
model, it verifies all cohort bytes, committed input blobs, explicit selections,
ordinary parser admission for all 360 cohort queries, the public runtime freeze
and all original384 comparison inputs. The native checkout includes history so
the public freeze object can be verified directly.

The model campaign retains the existing approved sealed MiniLM, interpreter
origin checks, numeric profiles, ordinary batching, native outbound rules and
owned cleanup. Its stages are:

1. Execute and retain the complete384 ordinary comparison.
2. Execute the unchanged separate calibration and both rankings on all five
   original axes; retain the exact diverse aliases.
3. Apply the unchanged calibration confirmation and legacy topic gate. A
   prerequisite failure remains a failure and stops later model stages.
4. Execute all four exposed topic/selected pairs and the independently authored
   v5 pair, once each, using the existing ordinary evaluator and exact sidecars.
5. Verify native isolation after inference, restore owned native state and audit
   all 21 raw report identities and paired rankings.
6. Require all 15 default reports and apply the original policy to **all five
   cohorts**. Every exposed or new recall, FPR, latency, scope and quote failure
   contributes to the final FAIL. There is no average that can hide a failing
   cohort and no preference for whichever report passes.

An all-pass result is still
`AUTOMATIC_CRITERIA_PASS_PENDING_INDEPENDENT_EXECUTION_REVIEW`; D12-B remains
`NOT_DECIDED` in the receipt. An invocation without the new registry can only
produce the separately named exposed-regression result with fresh qualification
`NOT_RUN`. The actual workflow always supplies the new registry.

## Commands in the existing native workflow

Publish the reviewed proof commit with parent6030 onto the existing
`res11/plan6-semantic-completion-20261209` branch using the current remote-head
comparison. This ordinary push triggers the complete source/native workflow.
Do not run the following isolated commands outside its source, model and native
isolation setup. No duplicate workflow or parallel model campaign is needed.

The two changed native invocations are:

```powershell
$p3 = 'docs/acceptance/evidence/res11-selected-scope-calibration-20261209/selected-scope-coverage-calibration-v3'
$protocol = 'docs/acceptance/res11-source-phrase-boundaries-20261209/successor-protocol.json'
$registry = 'tests/search/fixtures/plan6_independent_v5_registry.json'

& $env:CARR_SOURCE_PYTHON -B scripts/replay_selected_query_development.py `
  --predictions "$p3/predictions.json" --selection "$p3/selection.json" `
  --protocol "$p3/protocol-before-selection.json" --successor-protocol $protocol `
  --model-dir $env:CARR_TEST_MODEL_DIR --expected-source $env:EXPECTED_SOURCE `
  --output res11-model-results/selected-product-replay.json

# Existing calibration, all21 actual evaluations, receipt identity audits and
# before/after native isolation plus owned cleanup remain mandatory in between.

& $env:CARR_SOURCE_PYTHON -B scripts/qualify_independent_retrieval.py `
  --reports res11-model-results --expected-source $env:EXPECTED_SOURCE `
  --successor-protocol $protocol --independent-registry $registry `
  --output res11-model-results/independent-successor-qualification.json
```

Every CLI error remains nonzero. Output files reserve one original execution;
native artifacts upload under `always()` even after failure. The harness does
not rerun a failed model call, replace its first output or convert an incomplete
query into an abstention.

## Local validation and outstanding gates

The final four protocol/replay/qualification modules passed 123 cases with no
failures or skips. This includes the two guards that bind the exact independently
reviewed label receipt, both to its SHA256 and to the committed execution input.
The immutable runtime tree and all supplied fixture/review hashes match exactly;
the original numerical assessment, cohort validation, parser admission, report
identity and native isolation functions are AST-identical to b150.

The retained 30-module local source invocation passed 28 complete modules. Two
unchanged PDF preview cases raised the shared broker's `ResourceTimeout` before
heavy work started; the one retained retry reproduced those resource failures.
The affected modules otherwise passed 89/90 and 197/198 cases. No further retry,
resource-limit change, skip or weakened test was introduced. The full invocation
preceded the final two label-review tests, which passed in the final affected
modules. This local result is not a clean full-source pass. The workflow retains
its mandatory complete source job on both operating systems before any model
call; native inference cannot start until that gate passes.

`successor-local-validation.json` records exact counts and log hashes;
`successor-source-validation.log`, `successor-protocol-validation.log` and
`successor-pdf-resource-retry.log` retain the first source results, final affected
modules and the single resource retry respectively. There has been no actual
model execution for this successor in this worktree. Semantic quality remains
`NOT_RUN`, and D12-B remains `NOT_DECIDED`.

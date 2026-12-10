# Frozen P3 behavior through the selected-source API

## Runtime and limits

The immutable runtime freeze is
`504e2217641076d97d3b3bb4c791908419752e5b` (local equivalent
`4dff515805e7300d4efe3c7b24f5c343a82dc4dd`, tree
`f6878c49aaac4dda8c3c3bb2edb016be2f3f794a`). Its sole production change
relative to `6e00de6d4790225d4335526b0ee97c94f335fec6` is the selected
immutable policy and its provenance: hit `.25`, query `.25`, coverage `.21`.
All routing, locator validation, workspace authority, caches, cursor binding,
ranking choices and global `.435/.30/.25` behavior remain the existing source.

This represents the already-frozen P3 candidate
`cfd7ec2d64abf63e508727089af7eb311382205b`, whose selected query gate is absent,
coverage is `.21`, and ordinary hit floor is `.25`. For finite scores at that
fixed hit floor, `max(scores) < .25` is exactly the original P3 no-eligible-hit
fastpath. Both use the same first four eligible anchors, same-window concept
coverage and final hit ordering. There is no new numeric selection.

The equivalence is limited to the ordinary fixed selected profile. The existing
API intentionally keeps selected hit `.25` independent of global diagnostic
configuration. Configurable global thresholds remain supported and unchanged;
this is not a claim that old P3 diagnostic hit overrides are equivalent. Exact
wall-clock latency, cancellation timing and full product quality require the
ordinary Windows execution. The frozen policy and its 2000 ms limit are unchanged.

The selected descriptor identity is
`8df1306917f51fdce61552e6f17503c068d7e9bf5ef151ff4eb556f0ae1a2e0a`.
The original protocol and selection are, respectively,
`fe0cda91ed4770dca10691ac2839adabb6c2fcb32cd50a0470ba8ab068a0eda2` and
`ac72d67b4532d0af289e13c8d4df74f7ba04c1fef27f27bf381382bf979aae6b`.

## Ordinary384 replay

The four original P3 files are copied byte-for-byte from their existing frozen
source under:

`docs/acceptance/evidence/res11-selected-scope-calibration-20261209/selected-scope-coverage-calibration-v3/`

They are `protocol-before-selection.json`, `approval-before-selection.json`,
`selection.json` and `predictions.json`. The prediction SHA256 is
`1bc92266df47ca5d301866ba9676f0570a4ee31401d7995908ee61a174260c5e`.
The unchanged master calibration SHA256 remains
`3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683`.

The replay consumes the original 384 Boolean predictions directly. It does not
load a score matrix, invoke a selector, observe rank internals, alter the normal
model profile or make extra model calls. The expected development result is
89 admitted and 295 rejected scopes: 36/36 positive and 53/348 negative
admissions. The latter divides into 29/192 wholly-negative-query pairs and
24/156 wrong-edition pairs. True-negative query-any admissions are 9/12.
These are development counts and do not establish independent quality.

Use the existing normal workflow interpreter and approved sealed model:

```powershell
$p3 = 'docs/acceptance/evidence/res11-selected-scope-calibration-20261209/selected-scope-coverage-calibration-v3'
& $env:CARR_SOURCE_PYTHON -B scripts/replay_selected_query_development.py `
  --predictions "$p3/predictions.json" `
  --selection "$p3/selection.json" `
  --protocol "$p3/protocol-before-selection.json" `
  --model-dir $env:CARR_TEST_MODEL_DIR `
  --expected-source $env:EXPECTED_SOURCE `
  --output res11-model-results/selected-product-replay.json
```

The receipt schema is `res11-selected-product-replay/2`. It binds the canonical
P3 source, all three original input hashes, actual profile identity and every
explicit query/edition outcome. The prior 1200-second total deadline, single
output reservation, partial evidence, model/source re-verification and original
failure retention remain. Query-any denominators include only queries with all
16 scopes completed; unfinished scopes cannot become synthetic abstentions.

## Eleven default reports and the fresh registry

`qualify_independent_retrieval.py` retains the original policy SHA256
`09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62`.
Its required primary report stems are:

- The original five diverse-default aliases, with all five relevance reports
  still produced and identity-checked by the existing workflow.
- `regression-topic` and `regression-selected`: original exposed v1.
- `regression-v2-topic` and `regression-v2-selected`: the complete external v2
  used by the first6e execution.
- `independent-topic` and `independent-selected`: a new, separately frozen v3.

This is 17 retrieval evaluations including both original ranking choices and
the existing global calibration, plus one ordinary384 replay. The consumer
applies the same frozen bounds to every topic/selected pair and retains each
exposed failure even if the fresh pair passes. The original6e 23/24 failure and
all its raw receipts remain unchanged.

`COHORTS` names v1; `EXPOSED_V2_COHORTS` retains the exact external v2 hashes.
The new pure helper `load_fresh_cohorts(registry_raw)` reads this committed file:

`tests/search/fixtures/plan6_independent_v3_registry.json`

The exact registry shape is:

```json
{
  "schema": "carr-independent-retrieval-cohort-freeze/1",
  "runtime_freeze_source": "504e2217641076d97d3b3bb4c791908419752e5b",
  "cohorts": {
    "topic": {"file": "plan6_independent_v3_topic.json", "sha256": "AUTHOR_FROZEN_SHA256"},
    "selected": {"file": "plan6_independent_v3_selected.json", "sha256": "AUTHOR_FROZEN_SHA256"},
    "selection": {"file": "plan6_independent_v3_selected_selections.json", "sha256": "AUTHOR_FROZEN_SHA256"}
  }
}
```

The shown placeholders are documentation only and cannot pass validation.
The author supplies the three distinct actual lowercase SHA256 values after
freezing the new facts. The helper returns the same `{key: (filename, hash)}`
mapping accepted by `verify_cohorts`; the final receipt additionally binds the
registry bytes. The registry and all three inputs must match exact Git blobs at
the expected execution source; an untracked registry cannot bypass this check.
Missing, changed, reused or incompletely named inputs fail.
Authorship, chronology and independent label review remain separate evidence.
The earlier unused cfd-associated cohort stays unused with its original
association; it is not relabelled as this v3.

The consumer CLI remains `--reports`, `--expected-source`, and `--output`.
Actual source/runtime binding, native isolation and owned cleanup remain
required. Automatic arithmetic success still means pending independent
execution review, with D12-B and factual-answer support explicitly undecided.

# D12-B development diagnostics, 2026-12-09

Status: **failed candidate retained; D12-B acceptance NOT_DECIDED**.
No application default, model bundle approval, final build or release status is
changed by these diagnostics. All original fixture bytes and previous failed
reports remain intact. The fresh independent acceptance corpus was not exposed
to the implementation worker or executed for this candidate.

## Observed results

All three runs use the unchanged original gold fixture
`tests/search/fixtures/res11_retrieval_gold_v1.json`, SHA256
`fcec3da96b0c744a10ca81f49f6737b077a4e1567e405037330e5a64c9389217`.
It has 18 positive queries, each with three relevant editions, and six negative
queries. Its edition precision@5 ceiling is therefore 0.60, not 1.00.

| Actual local execution | Recall@5 | MRR@5 | Precision@5 | Negative-query false positives |
| --- | ---: | ---: | ---: | ---: |
| Receiver MiniLM, original .25 cutoff | 1.0000 | 1.0000 | .6000 | 4/6 |
| MiniLM plus previously fixed prominence .20 | 1.0000 | 1.0000 | .6000 | 3/6 |
| MiniLM .25 followed by BGE INT8 logit >= 0 | .1667 | .3333 | .1000 | 0/6 |

The first two reports were executed at receiver
`a2d16463c5a3a166aeb4b05d0ba7acd2a4faff3f`. The third used source parent
`27abb23a768aa4c03cc4b100cb4668fe7a89bed3`, including the received #3606
question-corroboration ranking changes. That rank-only change does not add a
negative-query admission rule. The new diagnostic script was frozen in commit
`26da610d`, script SHA256
`5751e08ba53845b43cd403dfed072f32b7c3ab545f3683aa418884ff12e1527e`.

Every reported hit passed the existing original-source/context/copy/citation
checks. The zero-logit cascade executed 144 real reranker pairs. It took about
8.54 seconds to load both models and had search p95 about 1.88 seconds on this
Linux diagnostic host; this is not Windows performance qualification. The
original precision denominator and all original negative cases are preserved.

The prominence candidate does not adequately remove unrelated queries. The
zero-logit cascade rejects too many useful sources: twelve positive queries
return nothing and every positive loses at least one relevant edition. Its
perfect negative result cannot compensate for this failure. Neither candidate
was promoted or evaluated against the fresh acceptance corpus.

## Exact optional model diagnostic

The existing approved MiniLM assets are unchanged. The additional diagnostic
uses FastEmbed 0.9.1's registered `BAAI/bge-reranker-v2-m3-int8` with ONNX Runtime
1.32.0, CPUExecutionProvider, two threads, four pairs per batch and at most 512
tokens for the entire query/source pair. It admits only windows already admitted
by MiniLM .25. It cannot broaden source authority or replace quotation checks.

The ONNX repository is
<https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX>, revision
`6f5ff65298512715a1e669753bc754d2bc8f367b`. Model SHA256 is
`912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`.
All six local asset hashes are pinned in the script and were checked against
publisher LFS SHA256 or Git blob identities at acquisition, then checked locally
before initialization and after inference. Asset directories and files must be
regular, unlinked local objects. No weights are committed here.

The base model card at
<https://huggingface.co/BAAI/bge-reranker-v2-m3/tree/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e>
declares Apache-2.0. Its exact README SHA256 is
`c887aa6dd2598f908bf0582ca7068cc816585c7a1b6a07df305b631ede0cb174`.
This diagnostic records the upstream declaration; it does not add a model to
the application's approved distribution or bootstrap process.

Python socket operations were blocked for application evaluation, with the
existing telemetry opt-outs in effect before native initialization. Native
egress remains **NOT_MEASURED** in the local receipts. No cloud inference was
used. Source/contract tests are not model-quality or firewall evidence.

## Why calibration is required before another candidate

The public upstream panda sanity pair gives logits approximately -7.56 for an
irrelevant passage and +5.36 for the relevant passage, consistent with the
expected scoring direction. Valid development gold pairs can nevertheless have
negative logits (the English nutrient/water pair is about -4.04). A zero logit
is therefore not an established discovery-relevance boundary for this domain.
These are ranking signals, not factual entailment or calibrated probabilities.

The same known/public pairs also expose dynamic INT8 batch dependence: the
largest difference between batches of one and four was 0.34944 logits. A
single-pair repeat after reversing pair order was identical. Accordingly, any
new independently calibrated profile will use batch size one before calibration
inference. This change is motivated by stable per-pair input, not a held-out
score. `bge-batch-invariance.json` preserves the observation.

A separate worker owns the new calibration corpus and a selection rule fixed
before scoring. The fresh acceptance corpus remains withheld. The independent
calibration scorer performs no threshold selection and emits exact model,
profile, fixture and source hashes. A calibrated profile must still pass actual
application regressions and independent acceptance before production activation.

## Independently calibrated follow-up: rejected

The separate worker froze 80 calibration pairs, labels, protocol and selector
before inference. The dataset SHA256 is
`78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e`.
The rule requires at least .95 positive-pair recall per query language, then
minimizes negative-pair FPR and chooses the largest observed threshold on ties.
The single actual run selected **-4.850573539733887**, with batch size one:
38/40 positives admitted, 12/40 negatives admitted (FPR .30), and returned-pair
precision .76. Both query languages had 19/20 positive recall and 6/20 negative
false positives. No label, threshold, model or language-specific variant was
tried after these outputs. The `calibration` directory preserves the complete
independent protocol, labels, data, raw scores and deterministic candidate table.

The resulting full application candidate was frozen in commit `9665c058`, runner
SHA256 `be322e26a9e6b391e4afe7e64cfb225c8826c23d48fc72e791b2a59a668faeb8`.
Its unchanged regression results are:

| Legacy fixture | Recall@5 | MRR@5 | Precision@5 | Negative-query false positives |
| --- | ---: | ---: | ---: | ---: |
| Original gold | .703704 | .944444 | .422222 | 0/6 |
| Morphology topic projection | .828125 | 1.000000 | .662500 | 0/8 |
| Morphology answer projection | 1.000000 | 1.000000 | .300000 | 8/16 |

The original source/context/quotation/citation checks passed in all three actual
runs. Independent arithmetic verification matched all three receipts; the topic
and answer projections had identical actual rankings in both modes. The answer
negative failures remain recorded as answer-support diagnostics, distinct from
discovery relevance. The substantial original-gold edition recall loss from 1.0
to .703704 rejects this per-window model candidate for production even though it
removes those unrelated queries. No fresh acceptance inference was performed.

The fourth scheduled process, frozen-edition topic evaluation, terminated with
SIGKILL 9 and produced an empty report. Its cause was not measured; no memory
failure is asserted. The frozen-edition answer evaluation was not reached. The
three completed receipts, both immutable morphology projections and exact
execution status are retained in `calibrated-regressions`. These last two cases
are not claimed as executed or passed. Given the already decisive quality
regression, no repeat heavy inference or model promotion followed this failure.

## Final query-only diagnostic: execution incomplete

After the per-window recall loss, a separate final diagnostic keeps the exact
selected threshold and uses BGE only to admit the whole query. One complete
passing pair returns the original MiniLM ordering and all its eligible windows;
the first such pair stops extra inference. This new decision rule does not
inherit the pair-calibration metrics as a quality certificate. No threshold,
weights, language rule, fixture or label was changed.

Cached pair counts predict admission of 17/18 original-gold positives and all
16 morphology-topic positives, with none of the 14 genuine negatives admitted.
Gold ordinal 10 (Ukrainian soil cover and erosion query) has no passing pair.
These are deductions from earlier pair receipts, not an actual query-cascade
evaluation. The frozen implementation is commit `dc6fbc8b`, script SHA256
`2508d71bf0225540c3406cab8d5111b2b538171ff026669c28d1324bcfd04419`.

Its first gold subprocess terminated with SIGKILL 9 before writing a report;
the cause remains NOT_MEASURED. Reported peak child RSS was 1,087,172 KiB.
Remaining fixtures and fresh acceptance were not run. No local heavy repeat
followed this second termination. The final source-contract set passed 89 tests;
that result does not establish model quality. The exact attempt status and
cached deductions are preserved in `query-cascade-execution-status.json`.

The separate `query-floor-calibration-intent-audit.json` agrees with all twelve
original negative labels of MiniLM's pre-existing calibration corpus: each asks
about a different subject or relationship, rather than a missing detail of the
studied relationship. It changes no fixture, score, threshold or gold label.

## Reproduction

From `carr-library`, with the pinned source dependencies and separately verified
local model directories:

```bash
PYTHONPATH=src:. python -B scripts/evaluate_retrieval_cascade.py \
  --fixture tests/search/fixtures/res11_retrieval_gold_v1.json \
  --model-dir MINI_LM_DIRECTORY --reranker-dir BGE_DIRECTORY --k 5
```

The diagnostic's default is the rejected zero-logit profile described above.
Boundary, original metric and received semantic-window tests:

```bash
PYTHONPATH=src:. python -B -m pytest -q \
  tests/search/test_retrieval_cascade_diagnostic.py \
  tests/search/test_retrieval_evaluation.py \
  tests/search/test_thematic_semantic_windows.py
```

Observed result: **80 passed**. The doubles verify candidate authority, exact
pair token coverage, malformed scores/counts, cancellation and bundle rejection;
they do not stand in for the real model execution recorded above.

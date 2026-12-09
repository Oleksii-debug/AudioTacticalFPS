# Exact Windows query-admission diagnostic, 2026-12-09

The single [Windows execution](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48317577391)
completed successfully at source `8acfb8beadc6b282b1bffbea987479d95619915f`.
Its complete Git tree `35ab824719c49c59f9e03587a30ede956dafc679` is identical to
independently reviewed local source `2ef2c8c10db27fde2117c2125b1abdeb2e29b7b0`.
This directory records the execution and its limitations; it does not mark
Plan 6 D12-B or the whole plan complete.

All 95 source contracts, three actual model cases, exact source/profile audit,
native outbound checks before and after inference, and owned firewall cleanup
passed. The actual application distribution was not installed: the diagnostic
exercised the source LibraryApp path with the explicitly injected fixed candidate.
No additional model execution was performed by the receipt auditor.

## Candidate that actually executed

The unchanged approved MiniLM model admits windows at cosine similarity >= .25.
For each query, the diagnostic tests those eligible windows in MiniLM order with
the pinned BGE reranker. The first complete query/passage pair whose raw logit
is >= **-4.850573539733887** admits the query. Admission returns the entire
original eligible MiniLM ordering unchanged. If no pair passes, the semantic
list is empty. Source materialization and the existing explicit lexical path
remain inside the original application harness.

The BGE model is `onnx-community/bge-reranker-v2-m3-ONNX` revision
`6f5ff65298512715a1e669753bc754d2bc8f367b`, model file SHA256
`912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`.
The exact profile uses CPU, two threads, batch one and complete pairs of at most
512 tokens. Raw logits are relevance scores, not answer probabilities or
evidence that a factual claim is true. The query algorithm SHA256 is
`2508d71bf0225540c3406cab8d5111b2b538171ff026669c28d1324bcfd04419`.

The independently selected original threshold, labels, fixtures, and metric
denominators remain unchanged. The separate sensitivity calculation below was
performed after this execution and does not change it.

## Original metrics

| Historical fixture | Positive / negative queries | Recall@5 | MRR@5 | Precision@5 | Negative FPR |
|---|---:|---:|---:|---:|---:|
| Gold | 18 / 6 | .944444 | .944444 | .566667 | 0/6 |
| Morphology topic | 16 / 8 | .968750 | 1 | .775000 | 0/8 |
| Frozen edition topic | 20 / 4 | .587500 | 1 | .470000 | 0/4 |

These are the existing edition-ranking metrics. Missing ranks continue to count
as misses; neither the precision denominator nor the relevant-document sets
were changed to improve a result.

The gold query gate rejects one positive, Ukrainian ordinal 10:
«Захист родючого шару похилих сільськогосподарських ділянок рослинним покривом».
Ukrainian gold recall/MRR is 5/6 = .833333; English and Slovak are both 1.

Morphology admits every positive query. Slovak ordinal 19 has edition recall .5,
giving Slovak mean recall .875. Ukrainian and English recall are 1.

Frozen edition topic admits all 20 positive queries. Nineteen have incomplete
top-five edition recall; the unchanged MiniLM ordering remains visible.
Recall by query language is UK .500000, EN .642857, SK .607143. This diagnostic
does not repair that ordering weakness or qualify selected-edition behavior.

## Measured resources and integrity

| Fixture | Search p95 | Full-process peak working set |
|---|---:|---:|
| Gold | 1.044 s | 2,049,548,288 bytes |
| Morphology topic | .595 s | 2,061,049,856 bytes |
| Frozen edition topic | .521 s | 2,063,896,576 bytes |

The Windows peak-working-set measurement includes model load. It describes this
host and workload, not a universal memory bound. Search timing excludes reopened
context and copy verification; the exact scope is retained in each raw report.

The receipt audit recomputes ranking arithmetic and verifies fixture hashes,
the seven production module hashes, harness/helper hashes, both model manifests,
runtime versions, original calibration provenance, and per-case admission counts.
All three reports match. Source/quote/citation checks are reported PASS by the
exact execution harness; the receipt auditor did not rerun those actions.

The actual Python interpreters were subject to native process-scoped outbound
block rules throughout inference. Before/after rule checks and owned cleanup
passed. Native connection attempts are **NOT_MEASURED**. Python socket operations
were also blocked. Do not recast these policy checks as observed zero attempts.

## Evidence and retained boundaries

- `raw/` retains every textual member of GitHub artifact 16293706864 byte for byte,
  including all three reports, original projected morphology fixture, failed-output
  channels (empty on this successful run), acquisition, dependency, source-test,
  source-origin and firewall receipts. No ZIP or weights are included.
- `independent-receipt-audit.json` contains the separate arithmetic/source-identity
  audit and every positive with incomplete edition recall.
- `provenance.json` binds the run, job, artifact digest, source, workflow and limits.
- `manifest.json` inventories file sizes and SHA256 hashes in this directory.
- `calibration-sensitivity-100pct/` contains the one declared post-results policy
  comparison over the original raw calibration scores, with no inference.

The historical zero-logit and calibrated per-window failures, plus both local
SIGKILL attempts, remain preserved at the source commit under
`carr-library/docs/evidence/res11-relevance-cascade-20261209/`. A successful
Windows execution supersedes neither those measurements nor their limitations.

Fresh acceptance remains **NOT_RUN**, production activation remains **false**,
and quality acceptance remains **NOT_DECIDED** by this evidence package.
The BGE license declaration and exact publisher provenance are recorded;
product redistribution and native application profile integration require their
own bounded review. No model or application default changed.

Publish these receipts on the control/receiver branch. An evidence-only push to
the diagnostic branch would match its broad `carr-library/**` trigger and cause
an unnecessary second heavy execution.

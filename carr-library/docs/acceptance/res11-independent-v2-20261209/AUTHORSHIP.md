# Plan 6 independent source-discovery cohort, v2

This package contains new, original fictional sources and source-discovery labels authored after the implementation freeze identified below. The author did not read the implementation, earlier fixture contents, earlier scores, earlier reviews, or external sources. No retrieval or embedding inference was run while authoring. No real personal information is used.

## Fixed implementation and policy

- Root-supplied source commit: `18a0961631d39a922f752d79fd819c4d774e9779`.
- Root-supplied tree: `e257e59e96de263df9b9e0ae10f1033be3d9e06a`.
- Parent commit: `cab982b81db140aa95f3d9ebfc07d65e8b527ea7`.
- Root reported the four changed files read back exactly at `2026-12-09T17:03:49Z`, then issued BEGIN. The author did not inspect those files.
- First author clock observation after BEGIN: `2026-12-09T17:04:18Z`.
- Unchanged acceptance policy SHA-256: `09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62`.

## Projections

Both fixtures contain the same 12 works and the same 24 distinct original edition texts. Each work has an English workshop edition and a separately worded Ukrainian expanded edition. These are synthetic editions, with no claim of historical publication.

Each projection has 36 queries: 12 positive and 6 negative in English, and 12 positive and 6 negative in Ukrainian. The query wording and order are identical between projections.

The topic projection searches the complete collection. Its sidecar contains only null choices. Each positive query concerns one work, with both genuinely relevant editions labeled.

The selected projection records an explicit, stable document identity for every query in a separate hash-bound sidecar. English positive queries select the Ukrainian edition; Ukrainian positive queries select the English edition. Thus all 24 original editions are used as positive selected identities and the projection exercises cross-language source discovery. Selected relevance is exactly the intersection of full-collection topic relevance and the explicit selected identity. The choice is never inferred from a year, edition label, or relevant-answer judgment.

The 12 negative query forms describe 6 absent topics in both languages. These topics are absent from all 24 sources before selection. They do not ask for a fact missing from an otherwise relevant source.

## Source and label evidence

Files under `sources/` are the original source bytes. Each file equals its fixture text encoded as UTF-8 without an added newline. `source_registry.json` binds each identity to its work, edition, exact source hash, and an exact supporting passage. Both fixture document arrays are byte-equivalent when serialized canonically.

`plan6_independent_v2_labels.json` gives the rationale and supporting exact source quote for every positive topic label, the exact selected identity, the selected-label intersection, and the full-collection basis for every negative. A separate reviewer should inspect all positive included and excluded sources and all negative-topic absence labels without consulting runtime behavior or retrieval results.

These labels concern source discovery. They do not certify generated answers, factual entailment, answer completeness, professional language quality, or release acceptance. The policy thresholds remain unchanged.

## Provenance boundaries

Author: ChatGPT agent `/root/retrieval_v2_author`. Automated integrity checks establish hashes, identity relationships, bounds, counts, and quote containment. They are not an independent semantic relevance assessment. Any independent agent review is explicitly identified as model-authored review rather than human assessment.

All creation and verification in this package is local and file-based. No embedding/model runtime, web request, or remote mutation is authorized to the author. Publication and actual qualification are separate root-controlled steps.

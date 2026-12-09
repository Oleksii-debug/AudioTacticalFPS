# Plan 6: source discovery and query admission

Status: **actual calibration completed; candidate .40 frozen; independent
qualification NOT_RUN**. This document fixes the method before the
new independent cohort is exposed to its implementer. It changes no legacy
fixture or acceptance threshold and makes no D12-B DONE claim.

## Product contract

`RELEASE_PLAN_UK.md` Plan 6 requires literal, logical, thematic, semantic and
cross-language search with positive and negative queries and exact source
citations. `acceptance.md` G3 requires scoped retrieval, held-out relevance
measurement and no fabricated pages or quotations. `ACADEMIC_SEARCH.md` and the
native `search_result_notices.py` distinguish finding sources from establishing
that a source answers a question. `UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md` V3-08 also
requires source-grounded generated research answers with abstention: that
assistant capability remains separate and open; MiniLM similarity cannot pass it.

The current search API diversifies by explicit catalog work before result limits.
It does not infer a work or selected edition from a title, year, model similarity
or gold labels. The actual selected-edition route is
`LibraryApp.search(..., edition_id=stable_catalog_identity)`.

## Why query admission is separate from hit selection

The existing .25 cutoff admits individual source windows. Raising that cutoff
can discard lower-scoring cross-language editions even when a query has an
excellent match. The candidate adds a separately calibrated query-level floor:
at least one authorized window must meet the floor before the semantic ranking
is returned. An admitted query keeps the original .25 per-window cutoff, original
rank order and source identity. The gate uses no query terms, topic list, fixture
IDs, gold labels, median background score or corpus-size exception. It is not an
answerability detector or calibrated probability. Strict lexical matching stays
available under the existing hybrid contract.

The candidate source default is .40 after real calibration. Production acceptance
still requires the frozen legacy gate and independent qualification of that exact
profile. The original .25 per-window cutoff remains unchanged.

## Frozen calibration method

Use only `tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json`, SHA256
`3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683`.
`scripts/calibrate_query_admission.py` refuses other bytes and accepts no holdout
input. The existing grid is .25, .30, .35, .40, .45, .50, .55, .60, .65. At each
value it executes the ordinary production search with the exact approved sealed
MiniLM model and the unchanged .25 per-document cutoff. Full original receipts
and source checks are retained and independently recomputed.

Reuse the pre-existing calibration selector: retain overall and per-language
recall/MRR within .05 of baseline, minimize calibration negative-query false
positive rate, then maximize precision@k, then choose the smallest floor. This
loss allowance is a calibration constraint, not a new product acceptance limit.
The selected value must be frozen before examining or executing the new
independent acceptance cohort. A failed holdout is not used to select a new value.

### Actual calibration and frozen candidate

Run `48309094676`, job `148321168721`, source
`a837ebb94368192db416858d73579d952f16be1f` executed all nine fixed choices with
the approved local model. The selector chose **.40**. Calibration recall and MRR
both stayed 1.0; negative queries with results fell from 10/12 to 7/12. At .45,
one of twelve positives was lost, exceeding the predeclared loss allowance.
These observations do not constitute accepted retrieval quality. The complete
calibration artifact is `16287273398`, ZIP SHA256
`701c0130fdb33a9a260789e41ee350ec7998fd97dbed9e488a99a57b5796e6e5`.

The next run observes actual per-window cosine values on the same old calibration
fixture through the unchanged dot-product function. This opt-in observation
does not alter scores, ordering or admission, and is absent from ordinary
evaluation receipts. It can supply evidence for a principled confidence remedy
if the absolute gate fails regression; no new-cohort data is consumed.

`scripts/qualify_legacy_retrieval.py` requires all five original receipts and
the immutable #3606 reference. It recomputes receipt arithmetic, requires the
ordinary frozen profile and identical paired-axis ranking, then applies the
integrator's predeclared .05 overall/per-language recall/MRR loss bounds, .25
per-topic-axis FPR bound, and .10 pooled-topic FPR bound. It writes the full
decision before failing the job. A failed gate prevents independent-cohort
execution; all five original reports and original answer failures remain saved.

The Windows qualification workflow keeps the original five evaluations and
process-scoped outbound firewall assertions before and after calibration and
inference. It creates no application wheel or installer and publishes no model
weights or personal library data.

## Additive quality accounting

`scripts/retrieval_quality_contract.py` first verifies the complete original
receipt. It retains all original edition recall, MRR, precision@k, nDCG and
negative-query rates. Work recall and MRR use only the same first k displayed
unique edition rows; grouping never reaches deeper to obtain k distinct works.
Work MRR uses the real row position, including earlier rows of the same work.

Historical precision@k divides by k even when fewer than k relevant editions
exist. The additive report exposes that attainable ceiling. It also reports
precision with the actual returned unique-edition count as denominator, with
numerator and denominator preserved. Empty positive results score zero; an empty
negative has no precision value. Topic and answer-evidence labels must be
declared explicitly, and original answer-axis failures remain visible.

The optional `carr-retrieval-selection/1` sidecar contains the exact fixture hash
and one explicit document ID or null per query. It is supplied separately from
gold relevance labels. The production API receives the corresponding stable
edition ID; query text and printed edition labels never select the source.
The evaluator checks each returned edition immediately, and the independent
receipt auditor requires the original sidecar and rejects a different scope.
No returned result is insufficient evidence of recall; scoped positives and
negatives retain their separate metrics.

The independent integrator owns the frozen acceptance policy and fresh corpus.
An audit report deliberately stays `qualification: NOT_DECIDED`; measured
arithmetic, independent model execution, original-source integrity and a final
acceptance decision are distinct evidence.

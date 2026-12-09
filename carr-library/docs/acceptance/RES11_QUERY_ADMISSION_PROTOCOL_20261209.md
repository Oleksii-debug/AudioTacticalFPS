# Plan 6: source discovery and query admission

Status: **the .40-only and .40/.30 candidates failed the frozen legacy gate;
the next frozen candidate is query .435 / same-window bigram .30 / hit .25;
independent qualification NOT_RUN**. This document fixes the method before the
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

### Preserved .40-only failure

Native Windows run `48312261519`, job `148332232947`, exact source
`f03049d6b0e33add84a9e731a9b35e9a87d46bfc`, retained every original positive
recall/MRR result. Topical negative-query counts became 1/6, 1/8 and 0/4, versus
4/6, 2/8 and 0/4 in #3606. The pooled result **2/18 = .111111 fails the frozen
.10 requirement**; this failure is not rounded down or accepted. Both native
source suites passed 709 tests in 15 modules. Outbound process rules were active
before and after inference, and owned-rule/profile restoration passed; attempted
network activity was not measured. Artifact `16290483120`, ZIP SHA256
`53a04d901aec0783e905f3b896fca5521d78fa55f881216d88facd94b8c3f92a`, retains
all five reports and the failed gate.

## Frozen same-window concept coverage candidate

Actual calibration cosine observations show why another scalar cutoff or
top-minus-median gate is insufficient: some absent qualifying concepts receive
strong whole-window similarity, while valid cross-language paraphrases have
lower similarity. Generic subject overlap must not automatically substitute for
the additional concepts in the query.

The next candidate uses the same approved MiniLM and the existing
`question_terms` word lexer and function-word set. It creates overlapping pairs
of query content words, and spans of two, three or four source content words.
Internal original text, including intervening function words, stays in each
contiguous span. Single content words stay whole. Numbers, negations and explicit
uppercase labels are retained. No topic vocabulary, corpus IDs or gold terms are
added to the algorithm.

Inspect at most the four strongest windows meeting the original .40 query floor.
Within each window, take the best phrase similarity for every query phrase, then
the minimum across those query phrases. At least one window must reach **.30**.
Different windows cannot contribute different concepts to a passing query. Once
admitted, the existing .25 per-hit floor, full ranking, work diversity and source
identities are preserved. This is a retrieval heuristic, not factual entailment,
and it never establishes that an answer has been verified.

The protocol and grid (0, .05, ... .65) were declared before the calibration
phrase experiment. With all twelve positive calibration queries retained, .30
reduced negative-query admission from 7/12 to 4/12. At .35, one positive was lost;
the unchanged loss guard rejected it. The diagnostic used the actual approved
model on Linux with CPU memory arena disabled and phrase batches of eight to fit
the development executor; it is not native Windows qualification. The complete
production entrypoint is evaluated independently in the subsequent native run.
No new qualification-cohort query or label was consumed.

Native confirmation uses the complete production search path after saving all
five original reports. It requires the exact ordinary .40/.30 profile, all
twelve calibration positives with unchanged recall/MRR overall and in each
language, and no more than four of twelve negative queries admitted. A mismatch
is saved as a failure; the diagnostic probe is not a production PASS and neither
floor is selected again by this confirmation. Only native confirmation and the
unchanged legacy gate together permit the later independent-cohort execution.

Bounds are 24 query phrases, 384 phrases per source window, four candidate windows
and native batches of eight additional embeddings. The additional ceiling is
1560 phrase inputs, many of which reuse exact cached vectors. Cache keys retain
the exact workspace, edition, revision, original window and phrase text; cache
membership never supplies authorization. Every phrase repeats the full original
token-coverage and vector checks. Cancellation/deadline checks surround token
processing, each native batch, cache reads/writes and the bounded score matrix.
The matrix uses NumPy's direct float64 reduction without a BLAS thread pool.
No small-library or one-work exemption exists.

The receipt binds the .30 floor, complete phrase protocol, function-word digest,
additional module hashes and diagnostic-override state. An earlier .40-only
receipt cannot qualify as this candidate. Extra embedding counts and actual
search timing remain visible. The untouched-cohort p95 limit of 2000 ms is
unchanged. Each legacy axis executes in its own process; native ORT sessions are
not accumulated across those evaluations.

The Windows qualification workflow keeps the original five evaluations and
process-scoped outbound firewall assertions before and after calibration and
inference. It creates no application wheel or installer and publishes no model
weights or personal library data.

## Latest frozen candidate: uniform calibration refinement to .435

The .40/.30 bigram-only native run `48321775016`, source
`121171eb467f29a30711340aba66aff68e357340`, retained all original positive
metrics but still failed the pooled topic limit at 2/18. Calibration reproduced
twelve positives and four negatives. Both source jobs passed 728 tests in 16
modules; native before/after outbound rules and owned cleanup passed. Artifact
`16293074162`, ZIP SHA256
`835f587355e70b0ad7bc8f1206f33e94da0b79868eb4a0b6438cb6b9dd996312`, preserves all
six reports. Its inline post-inference confirmation encountered a script import
path error; independent recomputation confirmed calibration PASS and legacy FAIL.
The workflow-only import fix does not excuse that quality failure.

Three follow-up hypotheses remain diagnostic history. A mandatory contextless
unigram gate improved calibration to two negatives but lost a legacy positive
and left topic FPR at 2/18; it was rejected. Contextual raw and residual token
representations from the same sealed graph gave no eligible calibration
improvement; they were rejected. A fixed equal-weight geometric score retained
all calibration positives and three negatives but requires extra unit embeddings.
None of these additional channels is a production change in this candidate.

The integrator preregistered a uniform .005 refinement within the already
calibration-selected [.40, .45] interval, keeping the .30 bigram gate and the
same overall/per-language positive-loss guard and FPR/precision/lower-floor
selector. **.435** is the smallest eligible floor with three of twelve negative
queries admitted and all twelve positives retained. .450 loses a positive and
is rejected. The result ties the geometric alternative on calibration; the
predeclared cost tie-break prefers the existing query+bigram implementation.
This choice was frozen before any .435 legacy execution and before exposing the
new qualification cohort.

Production therefore changes only the whole-query default from .40 to **.435**.
The bigram floor remains .30, the hit cutoff .25, and diverse ranking is unchanged.
Model files, tokenizer, allocator, threads, ordinary full-text batch and phrase
batches remain unchanged. Native full-path calibration must retain all twelve
positives overall/per language and admit at most three negatives, followed by
the unchanged original-five regression gate. The untouched-cohort p95 limit
remains 2000 ms. No D12-B completion is inferred from calibration.

The frozen refinement protocol, exact original calibration probe, complete grid,
reproduction script and rejected-hypothesis evidence are retained under
`evidence/res11-query-floor-refinement-20261209/`. Protocol SHA256:
`2a265ba5ba7b1c2218d3cba77a650732e3cd31a3c04c33b8e5012d8f834228af`.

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

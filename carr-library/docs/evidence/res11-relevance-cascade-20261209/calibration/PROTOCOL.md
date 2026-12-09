# Independent relevance calibration protocol

Frozen before dataset scoring on 2026-12-09. This is a development calibration
set, never an acceptance set. The author has not seen model scores for these
pairs. No acceptance fixture contents are disclosed in this directory.

## Task and labels

The product retrieves passages useful for researching a query. `relevant=true`
means the passage addresses the query's subject AND the relationship or process
being researched. It may supply a direct answer, partial evidence, an observation,
or a study of that relationship that omits a requested numerical detail.
Relevance is not factual answer entailment. A topical passage remains relevant
when it does not establish the requested number, universal conclusion, or cause.
`relevant=false` means the passage is about another subject, another word sense,
or a neighboring subject that does not investigate the requested relationship.
Sharing vocabulary or the broad discipline alone is insufficient.

The intended dataset has ten independent topic families, each containing one
Ukrainian and one English query, a relevant passage in each language, and a
neighboring or word-sense negative in each language. The Cartesian products give
80 pairs: 40 positives and 40 negatives, with 20 positives and 20 negatives per
query language and ten positives/ten negatives in each of the four language
directions. Translations within a family are deliberately correlated. They do
not count as independent samples for confidence intervals or claims about a
population. All passages describe synthetic examples; their observations are
fixture content, not cited claims about real studies.

Some positive families explicitly omit a numerical detail requested by the query.
These are intentional discovery-relevance positives and must not be relabeled
after scoring. Label rationale is authored with the pair content, before scoring.

## Frozen model and runtime

Use the frozen semantic agent scorer at commit `90a664d2`, whose script SHA-256 is
`64bc240b12ff3c602df0d3c4e50d56a798eb83f9dfedc13cd2a7cccc9187750b`.
Model revision: `6f5ff65298512715a1e669753bc754d2bc8f367b`.
Model ONNX SHA-256:
`912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`.
Use CPU with two threads, batch size exactly one, complete query/passage pairs
of at most 512 tokens, and the scorer's exact pinned runtime and tokenizer.
Record all actual runtime versions and all input/model/source hashes.
Use raw finite logits, with no sigmoid or length normalization. A pair that
cannot be scored completely makes the calibration invalid; do not silently
truncate, drop, or label it irrelevant. Batch size is fixed because quantized
scores can depend on the other inputs in a batch.

## One deterministic selection rule

Admission is `logit >= threshold`, including equality. Consider each distinct
observed finite logit as a candidate threshold. Retain candidates whose positive
pair recall is at least 0.95 separately for Ukrainian queries and English
queries. With 20 positive pairs per query language, this permits at most one
miss per language. Among feasible candidates select the one with the lowest
false-positive rate over all 40 negatives; if tied, select the largest threshold.
Store the selected logit as a round-trip-safe JSON number. Language-direction
strata are reported separately but impose no additional calibration gate.

This procedure always has a feasible threshold when every required pair has a
finite score. That fact is not evidence that the classifier is useful. Report
the resulting negative FPR even if it is 1.0, all language and direction metrics,
the 80 raw scores, the complete deterministic candidate table, and every error.
No alternate model, special-case language threshold, query-form threshold,
additional data revision, or output-informed label change is permitted under
this protocol. If the result is poor, report failure of this candidate rather
than iterating on this set.

## Boundaries of the conclusion

This threshold is a proposed engineering parameter, not a quality certificate.
The calibration scores evaluate the reranker alone, without MiniLM filtering.
The complete frozen production cascade must still pass the original regression
fixtures and the separately frozen, unseen acceptance rubric. The historical
gold six and morphology eight genuine off-topic negative queries remain required
regressions. Source, edition, exact quotation, and citation integrity requirements
are unchanged. Existing retrieval precision, maximum feasible precision,
precision among returned results, and answer-support diagnostics remain distinct.

No D12-B or whole-plan DONE may be inferred from this calibration. If held-out
acceptance outputs are used to change the candidate, that fixture becomes
development material and a genuinely unseen evaluation is necessary.

## Audit sequence

1. Write and hash this protocol before authoring/scoring the dataset.
2. Author the synthetic dataset and its label rationale without scoring it.
3. Validate counts, unique pairs, allowed languages, and character bounds.
4. Freeze dataset, independent selector, and manifest hashes before exposing
   the calibration set to the scorer.
5. Score once with the frozen profile, preserve all raw outputs, then run the
   frozen deterministic selector once. Any operational rerun must preserve all
   previous outputs and state why it was needed.
6. Freeze the resulting candidate before any unseen acceptance evaluation.

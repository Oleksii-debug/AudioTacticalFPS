# Joint query admission: frozen development protocol

Status: **DECLARED BEFORE SCORING; NOT_RUN**. This is a new development
experiment on the existing BGE diagnostic branch, based on
`8acfb8beadc6b282b1bffbea987479d95619915f`. It does not replace the failed
pair-calibrated BGE candidate, the failed `.40` MiniLM candidate, or the failed
`.40/.30` concept candidate. No production model is activated here.

## Fixed input and decision

Use only `tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json`,
SHA256 `3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683`.
It contains 16 source documents and 24 whole queries: four positives and four
negatives in each of Ukrainian, English and Slovak. Texts, labels and source
identities remain byte-for-byte unchanged. Language is reporting metadata,
never an inference input. The separate 80-pair BGE calibration is not reused.

The ordinary approved MiniLM ranker supplies its original, authorized `.25`
window list. For each query, collect the actual MiniLM cosine for every supplied
window and one actual BGE logit for each MiniLM-eligible window. During collection,
score every eligible pair once, in the original MiniLM order, without early exit.
No word, phrase, `.40` query-floor or `.30` concept-coverage rescue is present.

Let M be the highest MiniLM cosine among eligible windows and B the highest BGE
logit among those same windows. The proposed decision is exactly:

`admit = eligible_nonempty AND ((B >= t) OR (M >= u))`.

A disabled channel is represented by JSON null, not an infinite numeric score.
An admitted query returns the complete original `.25` window list in its exact
order. A rejected query returns no semantic windows; ordinary lexical behavior
is unchanged. No individual window is filtered, reranked, or promoted. The
complete original application/source-verifying evaluator records the baseline.
All negative calibration queries must have no ordinary thematic results; otherwise
the selector refuses to equate gate admission with product false positives.
Positive baseline recall and MRR must be 1.0 overall and in every language.

## Frozen joint selector

The BGE threshold candidates are each distinct observed finite **query maximum**,
plus the disabled channel. The MiniLM fallback candidates are `.45`, `.50`, `.55`,
`.60`, `.65`, plus disabled. These are the already declared MiniLM calibration
grid entries above the separately calibrated `.40` query floor. This grid is
fixed before this experiment; no value is added after its outputs.

Evaluate the Cartesian product using the one stored feature matrix, with no
additional inference. Keep only candidates retaining **every positive query**
overall and separately in UK, EN and SK. Minimize the number of admitted
negative queries. Break ties by the highest MiniLM fallback floor, then the
highest BGE floor; a disabled channel sorts above every finite floor. Equality
passes both boundaries. Store every candidate, its per-language integer counts,
the selected pair and the complete unrounded scores. If no pair retains all
positives, fail rather than removing an input. A feasible pair is development
evidence only, even if its negative count is poor or zero.

This changes the calibration method, not any final acceptance limit. The old
reports and all their failures remain. No threshold is chosen from historical,
prospective or untouched-acceptance item outputs. This source accepts no such
fixture. Freeze any selected pair before later qualification; do not make a
legacy-fixture gate itself a threshold-selection loop.

## Exact execution and integrity

Reuse the approved MiniLM bundle and the already pinned diagnostic BGE bundle,
their existing publisher/file identities, FastEmbed 0.9.1, ONNX Runtime 1.32.0,
tokenizers 0.23.3, NumPy 2.3.5, CPU provider and two threads. BGE batch size is
exactly one; each complete query/source pair must fit the existing 512-token
contract. MiniLM keeps its complete 128-token window contract. No truncation,
missing score, non-finite value, foreign window or partial receipt is admissible.

The diagnostic observes MiniLM's existing `math.fsum` result through a module-local
delegate which returns the exact original value. It verifies one observed score
per supplied candidate and independently reconstructs the exact original `.25`
order before any BGE call. The original source file hashes are checked first.
The feature matrix binds each exact query hash, window locator, source-text hash,
cosine and logit. Labels are joined after inference from the fixed fixture only.

Model acquisition occurs only through the existing declared acquisition step.
Inference remains local behind the original Python socket boundary and owned
Windows process firewall rules. Cancellation/deadline checks surround candidate
admission, every native pair and receipt publication. Both bundles are checked
before and after use. Preserve native RSS, runtime versions, source/protocol/
model hashes, all raw receipts and owned-rule/profile restoration evidence.
Native connection attempts remain NOT_MEASURED.

The workflow executes this development input only. It does not automatically
run any historical or independent quality cohort. BGE remains diagnostic: its
license declaration and this calibration do not establish production runtime
admission, nor satisfy a policy pinned to the approved MiniLM alone. Original
five-axis regression, exact selected-edition/source integrity and a genuinely
untouched cohort under the fixed final gates remain separate requirements.

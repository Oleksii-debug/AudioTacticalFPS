# V2 development calibration: one monotone OR admission rule

Declared and locally committed on 2026-12-09 before viewing any MiniLM scores
for this calibration corpus. Earlier BGE calibration and original regression
results are known. This is a new development experiment, not an amendment to
the original 95% protocol and not a retrospective passing result. No production
source, immutable acceptance guard, label, old fixture or fresh fixture changes.

## Fixed inputs and execution

Use the unchanged original 80-pair corpus SHA256
`78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e`
and cached BGE raw-score receipt SHA256
`5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f`.
No BGE acquisition or inference is permitted. Preserve its batch-one, CPU-two,
complete-pair model/runtime identity and all prior results.

MiniLM uses the existing approved exact manifest and actual production
`OfflineSemanticRanker.rank` implementation from the reviewed diagnostic source
tree `35ab824719c49c59f9e03587a30ede956dafc679`. Its source SHA256 is
`10e42f2f2a41e7365d0109f830a130225178b4b6fae60b7fdeb51200f1c6967a`;
the actual `semantic_windows.py` source SHA256 is
`6c82c8b729cf762f2bdffa6c7486e9b724e7461bdb3fa4b94e7eedc164ce868d`.
Model revision: `faf4aa4225822f3bc6376869cb1164e8e3feedd0`.
Runtime: FastEmbed 0.9.1, ONNX Runtime 1.32.0, tokenizers 0.23.3, NumPy 2.3.5.
CPU provider only, two threads, existing embedding batch size 16, cold cache.
Each rank call contains exactly the query and its one exact source passage.

A tokenizer-only feasibility check found every query at most 34 MiniLM tokens
and every passage at most 75. All 80 passages are one complete unchanged
production `source_windows` span, within 128 tokens including special tokens.
Repeat these conditions during scoring; any exception invalidates the run.
Do not silently truncate, split, aggregate different text or drop a pair.

The scorer transparently records embeddings returned by the real delegated
engine during the unchanged rank method. It recomputes the identical `_unit`
normalization and `math.fsum` cosine, and checks that the actual returned key
agrees with the original .25 admission cutoff. It does not replace the model or
the production ranker's token/coverage/count checks. Labels never enter inference.
Keep the original candidate order. There is one bounded MiniLM run, at most
180 seconds overall, with all stdout/stderr/exit state retained. Verify local
model bytes before and after. No downloads or runtime package installation.
Python socket operations are blocked; native connection attempts are not measured.

The two-text cold batch is a valid execution of the unchanged production method.
It does not establish score invariance under another batch composition or warm
cache, so later full-application acceptance remains necessary.

## One deterministic selector

For each exact pair, admit when `BGE_logit >= b OR MiniLM_cosine >= m`, including
equality. Candidate threshold sets contain each distinct observed finite score
for the corresponding model, plus an explicit always-reject endpoint that
disables that branch. Retain the full Cartesian grid, including pure-MiniLM and
pure-BGE endpoints. No manually chosen threshold, special language threshold,
weight, alternate fusion rule or second scoring profile is considered.

Require every one of the 20 positive pairs in each query language to be admitted.
Select the feasible candidate with the lowest negative admission count over
all 40 negatives. Break ties in this fixed order:

1. Fewer active model branches.
2. Prefer MiniLM-only over BGE-only if one active branch suffices.
3. Higher MiniLM threshold.
4. Higher BGE threshold.

The last two rules apply numerically to active branches; the disabled endpoint
sorts above every finite threshold. Use integer counts for feasibility and
negative admission. Report overall, query-language and language-direction
metrics, the selected pair thresholds, all admission errors, both best
single-model endpoints, and the complete compact candidate table. Hash the raw
MiniLM scores and the selector. Do not select on any original or fresh fixture.

## Scope and stopping conditions

The corpus has 20 distinct queries, each paired with two relevant and two
irrelevant documents. It contains **zero whole-query negative examples**.
Pair FPR therefore cannot certify query-level FPR under any-witness aggregation.
Translations and within-family samples are correlated, not independent
generalization trials. The 100% constraint applies only to these 40 positives.

The proposed product use is query admission only, preserving original MiniLM
ordering and the .25 eligible-window cutoff. Aggregating the OR over eligible
windows is equivalent to a BGE any-witness gate OR a MiniLM maximum-query-score
floor. The latter is the existing MiniLM query-floor concept, not a new ranker.
Report every positive calibration pair below .25 without omitting it: such a
pair is an explicit production-eligibility gap, even if the pair-level OR passes.
A selected MiniLM threshold at/below .25 can make BGE redundant in actual use;
report that degeneration rather than claiming an independent improvement.

If the selected profile has poor negative admission, collapses to an already
available endpoint, or fails source/profile consistency, retain the result and
stop. No automatic original-regression, fresh-holdout or production execution
follows this calibration. Independent review determines any further bounded
step. Existing legacy guards, current profile failures and the fresh corpus
remain unchanged and authoritative.

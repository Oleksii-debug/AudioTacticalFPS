# P5 first joint-score development candidate

This donor prepares one finite development experiment. It does not establish
product quality, wire P5 into LibraryApp, change the P3 default, activate a
threshold, or replace P4 history. Model weights have not been downloaded or
executed by the author. Root owns publication, the separately reviewed Windows
workflow and the first actual collection.

## Fixed architecture and scope

The joint scorer takes the complete original query and one exact original
source window together. It returns the publisher's single raw classification
logit. It adds no instructions, lowercasing, stop words, qualifier rules,
vocabulary exceptions or query rewriting. The future runtime seam uses only the
same first four eligible whole-query windows: selected scope query/hit floor
0.25; catalog query floor 0.435 and existing hit floor 0.25. Source authorization,
whole-query embeddings, strict lexical OR and final ranking remain upstream.
The old atomic and contextual reductions are replaced by this joint gate when
a separately qualified P5 runtime is later implemented.

Every native call contains exactly one pair, with two CPU intra-op threads and
one inter-op thread. Four anchors therefore mean at most four serial calls.
This avoids assuming dynamic INT8 activation quantization is invariant to
batch composition. There is no joint-score cache; the old whole-query embedding
cache is separate. All complete pairs are checked before a native group starts,
and cancellation is checked around every native call, including the last one.

The publisher tokenizer metadata confirms the exact template
`[0, query, 2, 2, window, 2]`, zero type IDs, a 250002-entry vocabulary and 512 total
tokens including special tokens. Its original normalization remains intact.
Padding and truncation are disabled. The candidate independently encodes both
complete components and requires exact token equality with the pair. Overflow,
missing tokens, wrong shapes, unexpected graph inputs/providers and nonfinite
outputs fail explicitly. No prefix-only rescue is allowed.

## Exact resource authority

Publisher: [cross-encoder/mmarco-mMiniLMv2-L12-H384-v1](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/1427fd652930e4ba29e8149678df786c240d8825).
Revision: `1427fd652930e4ba29e8149678df786c240d8825`.
The approved graph is the publisher's `onnx/model_quint8_avx2.onnx`, 118620016 bytes,
SHA256 `6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b`.
The six-file registry pins every exact size and SHA256, totaling 135706519 bytes.
No Transformers, Torch, custom publisher Python, hub client or package installer
is involved in loading. Existing pinned ONNX Runtime 1.32.0, tokenizers 0.23.3 and
NumPy 2.3.5 are required. All six resource digests precede native loading.

The first metadata-only run 48427243047/attempt1 at source 828eff retained the five
publisher metadata/tokenizer files without graph weights or inference. Its
original artifact 16344427400 and receipt SHA256
`60ab6b6f6822f66b700b97b86237a2a161f56490e035685fc25cbfdee9f688e8` are bound in the
registry. Root's independent original archive is donor
`7ed5b2e64809269228be4882c4344f4511bf0bd9`. Both author and independent reviewer read
the actual JSON contracts. The pinned README declares Apache-2.0. Its training
language list does not explicitly name Ukrainian or Slovak; transfer remains an
empirical risk, not accepted quality.

The [publisher training source](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/blob/1427fd652930e4ba29e8149678df786c240d8825/train_script.py)
uses a ranking objective. Raw logits are not binary answerability probabilities;
zero and a sigmoid transformation do not establish an abstention threshold.

## One finite development observation

Only the immutable original 24-query/16-source fixture is used. Its SHA256 is
`3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683`.
The original first P4 collector already verified each of its 16 sources is one
complete ordinary source window before producing the archived 3f415 feature
report. P5 binds every query hash, source hash, start/end, original whole-query
cosine, lexical decision, source ordinal and historical P3/P4 bit to those exact
bytes. No new full-document shortcut or segmentation is substituted.

The observer retains 384 first raw pair scores, including diagnostic scores for
whole-query-ineligible windows. Those windows are excluded from the eligible
document maximum and final selected-scope projection. Complete token validation
of all 384 pairs occurs before the first scoring call. No warm-up, second model
instance or inference retry is scheduled. Full scorer-call times and total
load/validation/cleanup time are retained as development observations.

The pure selector performs no grid or fit. Its shared inclusive cutoff is the
minimum raw logit among all 36 original positive pairs, including any lexical
positive. This is the highest cutoff that preserves every positive at the
scalar gate. Negative scores and labels cannot choose that cutoff. The selector
then applies the unchanged strict lexical OR and whole-query eligibility,
reports all 384 predicted bits and every difference from P3 (89/295) and P4 (88/296),
and checks 36 positives, 12 per language, and the original 53-negative bound.
An infeasible result is retained; this program cannot search another threshold.

Acquisition has a 300-second cooperative deadline and a required 330-second hard
Windows supervisor. Collection has a 1200-second inclusive load/validation/
cleanup budget and a required 1230-second hard supervisor. A hard termination
retains the original INCOMPLETE/partial files and a separate supervisor outcome.
The first error is retained even if cleanup also fails. Python socket blocking
is not claimed as native isolation; the workflow must supply the existing
native before/after/cleanup proofs. No result here certifies the unchanged
2000ms product p95 gate.

## Source validation before the first model run

The three new suites passed 116 inert tests locally. After restoring 22 exact
baseline bootstrap files into the isolated checkout, the three new suites plus
seven applicable legacy suites passed 301 tests, 0 failures, 0 skips. Tests use
controlled token IDs/tensors and HTTP byte streams; none loads model weights or
uses network access. They cover inclusive mathematical boundaries, negative-score
independence, lexical/whole-query roles, complete negative records, late cleanup,
first-error preservation, exact anchors, cancellation, resource changes and
first HTTP failure/partial retention.

The first local 11-module collection attempt is preserved as a harness failure:
the sparse checkout lacked bootstrap, and the available Python 3.12 environment
lacked huggingface_hub for the unchanged packaging suite. No packages were
installed. The packaging suite and official pinned Python 3.11 Windows/Linux
source gates remain required CI checks; local tests are not a substitute.

Root's workflow is intentionally excluded from this authored donor. Its final
committed bytes must be included in the collector's strict source inventory.
The final source/protocol/resource review and official source gates must precede
the single actual 384 collection. A selected development cutoff still requires
a distinct public P5 runtime/profile freeze, ordinary 384 replay, unchanged old
and exposed regressions, fresh independent qualification, and explicit final
product activation before the broader plan can be marked complete.

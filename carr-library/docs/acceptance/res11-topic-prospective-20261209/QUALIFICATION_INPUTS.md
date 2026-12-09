# Frozen inputs and execution consumer

The protocol and independent approval are published in
`25b52e3293d9ed1a8052045d707a704aa909c9a2`. The consumer does not author
labels, run the model, select thresholds or change rankings. It validates the
frozen package, reuses `verify_retrieval_receipt.verify`, computes all 19 approved
numeric comparisons, and preserves a separate independent final review.

**Do not create `qualification-manifest.json` until both independent reviews and
the final adjudication are complete.** The workflow triggers only on a push
changing that manifest on `res11/prospective-source-discovery-20261209`.
Admission runs before dependency/model acquisition. Publishing the workflow or
consumer alone cannot trigger model inference.

## Ordinals

Strata, blind packets, independent reviews and adjudication use **zero-based**
query ordinals `0..79`. The original evaluator's case ordinals remain `1..80`
and ranking positions remain one-based. Audit rows record both `ordinal` and
`report_case_ordinal`; the model report remains unchanged.

## Corpus and strata

The fixture uses the existing `carr-retrieval-gold/2` object, with exactly
`schema`, `documents` and `queries`, at
`tests/search/fixtures/res11_prospective_topic_20261209.json`.

The separate strata file uses this structure, with all 64 documents and 80
queries in complete order:

```json
{
  "schema": "res11-topic-prospective-strata/1",
  "documents": [{"id": "document_id", "language": "uk", "subject_area": "area"}],
  "queries": [{
    "ordinal": 0,
    "information_need_id": "unique_id",
    "language": "uk",
    "cardinality": "one_or_two",
    "relation": "cross_language",
    "negative_kind": null,
    "topic_only": false,
    "forms": ["question", "paraphrase"],
    "no_copied_identifiers": true
  }]
}
```

Positive cardinality is `one_or_two` or `three_to_five`; relation is
`same_language` or `cross_language`. Negatives have null cardinality/relation
and `negative_kind: near_domain` or `unrelated`. Positive negative_kind is null.
Forms are `keywords`, `question`, `paraphrase`; overlays are booleans. These
annotations need semantic review; software checks identity, quotas and
label/language consistency, not linguistic truth.

## Blind packet and independent reviews

The packet has exactly these keys. Its document objects are identical to the
fixture's document objects. It contains no labels or per-query strata hints.

```json
{
  "schema": "res11-topic-blind-review/1",
  "documents": [],
  "queries": [{"ordinal": 0, "language": "uk", "text": "Exact query text"}]
}
```

Each of the two independent review files has **80 ordered judgments** and a
distinct reviewer. Documents absent from both lists are judged irrelevant.
Preserve original reasons and disagreements; an ambiguous document cannot also
be clear relevant.

```json
{
  "schema": "res11-topic-label-review/1",
  "reviewer": "independent_reviewer_id",
  "blind_packet_sha256": "exact_packet_sha256",
  "labels_seen": false,
  "rankings_seen": false,
  "judgments": [{
    "ordinal": 0,
    "relevant": ["document_id"],
    "ambiguous": [],
    "reason": "Independent source-based judgment."
  }]
}
```

Final adjudication binds the final labels, strata, exact packet and both review
files in manifest order. Every query where a reviewer differs from final gold
or records ambiguity requires an explicit resolution with the exact final IDs.

```json
{
  "decision": "ACCEPT_LABELS_BEFORE_INFERENCE",
  "fixture_sha256": "exact_fixture_sha256",
  "strata_sha256": "exact_strata_sha256",
  "blind_packet_sha256": "exact_packet_sha256",
  "review_sha256": ["first_review_sha256", "second_review_sha256"],
  "unresolved_disagreements": [],
  "resolved_disagreements": [{
    "ordinal": 0,
    "final_relevant": ["document_id"],
    "reason": "Documented pre-inference resolution."
  }]
}
```

The authoring receipt uses schema `res11-topic-authoring/1`, retains its provenance
and requires a nonempty `author` identity. Neither independent review may use
that identity; the two reviewer identities must also differ from each other.
All three identities must have no surrounding whitespace. The receipt binds `protocol_commit`
to `25b52e3293d9ed1a8052045d707a704aa909c9a2`, `protocol_sha256` to
`e7f1bb2efee36f133fd6966f6b8bbe2897ca49a30a45b67f031a9ceb7a822ba0`,
`candidate_inference_performed: false`, `prior_corpora_seen: false` and
`prior_rankings_seen: false`.
These are external attestations. Hash validation does not independently prove
their truth; final review checks their primary origin, timing and complete work.

## Final manifest

Paths are relative to `carr-library`. `files` must contain exactly the seven
roles below, each with a path and exact SHA256. Two separate review records have
distinct identities and file hashes. `corpus_commit` identifies the published
final corpus/strata frozen before inference; it can precede the manifest commit.

```json
{
  "schema": "res11-topic-qualification-manifest/1",
  "freeze": {
    "protocol_commit": "25b52e3293d9ed1a8052045d707a704aa909c9a2",
    "corpus_commit": "full_final_corpus_commit"
  },
  "files": {
    "protocol": {"path": "docs/acceptance/res11-topic-prospective-20261209/protocol.json", "sha256": "..."},
    "protocol_review": {"path": "docs/acceptance/res11-topic-prospective-20261209/protocol-review-candidate-convergence.json", "sha256": "..."},
    "fixture": {"path": "tests/search/fixtures/res11_prospective_topic_20261209.json", "sha256": "..."},
    "strata": {"path": "tests/search/fixtures/res11_prospective_topic_20261209_strata.json", "sha256": "..."},
    "blind_packet": {"path": "docs/acceptance/res11-topic-prospective-20261209/blind-packet.json", "sha256": "..."},
    "authoring_receipt": {"path": "docs/acceptance/res11-topic-prospective-20261209/authoring-receipt.json", "sha256": "..."},
    "adjudication": {"path": "docs/acceptance/res11-topic-prospective-20261209/adjudication.json", "sha256": "..."}
  },
  "label_reviews": [
    {"reviewer": "first_id", "path": "docs/acceptance/res11-topic-prospective-20261209/review-1.json", "sha256": "..."},
    {"reviewer": "second_id", "path": "docs/acceptance/res11-topic-prospective-20261209/review-2.json", "sha256": "..."}
  ],
  "runtime_bindings": {}
}
```

Fill `runtime_bindings` with SHA256 for the ten paths in
`qualify_res11_topic.RUNTIME_PATHS`: seven report-bound runtime modules, the
existing evaluator, its receipt verifier and approved Windows semantic lock.
The map must be the exact map from approved receiver
`27abb23a768aa4c03cc4b100cb4668fe7a89bed3`, not a new approval of the checkout.
Its canonical SHA256 is
`07705f94d17d07ba04e37e96081dcb02943faae23be2cf4748e43b26b6d77eed`.
Canonical bytes are `json.dumps(map, sort_keys=True, separators=(',', ':'),
ensure_ascii=True).encode('ascii')`. Admission first checks this pinned digest,
then checks each current file against the approved map. Replacing a runtime
file and rebinding its manifest hash is rejected. The auditor records the
approved receiver and map digest in its output.
Review other material dependency changes on a successor separately. The
placeholder example above is documentation, not an executable manifest.

## Commands and outcomes

Admission, from `carr-library`, before publishing the final manifest:

```bash
python -B scripts/qualify_res11_topic.py --manifest docs/acceptance/res11-topic-prospective-20261209/qualification-manifest.json
```

The workflow reuses exact #3606 dependency installation, approved model
acquisition and all three firewall step objects. It evaluates only the new
fixture with `.25`, CPU, two threads, `k=5`, then audits after firewall cleanup:

```bash
python -B scripts/qualify_res11_topic.py --manifest docs/acceptance/res11-topic-prospective-20261209/qualification-manifest.json --report res11-model-results/retrieval-prospective-topic.json --firewall-directory res11-model-results
```

A failed numeric gate returns exit 1 **after printing every gate and the
stratified measurements**. Original reports and firewall receipts are retained
by the always-upload step. Malformed/changed inputs are rejected. Numeric PASS
still carries `final_qualification: REQUIRES_INDEPENDENT_PRIMARY_EVIDENCE_REVIEW`.
The auditor's own SHA256 is recorded. No D12 state, accepted gate, production
runtime or source text is mutated.

The `audit-contract` workflow uses `res15_check_junit.py --pytest` and a separate
JUnit-file check. Skips, XFAIL/XPASS, deselection and incomplete test lifecycles
cannot produce a passing source gate. The source-test XML, text log and XML
audit are uploaded even when the job fails.

Source-contract review preserves both executions in `source-contract-review/`.
The initial complete three-suite run had **333 PASS and 1 FAIL**: the existing
rank-receipt test adapter did not accept the evaluator's existing `edition=`
keyword. The strict runner and XML checker both rejected that run. The adapter
now accepts the keyword and explicitly checks that this legacy fixture has no
edition label; its source-identity and expected-ranking assertions are intact.
The frozen evaluator was not changed.

After that test-only correction, the complete affected receipt and prospective
qualification suites report **291 PASS**, with zero failures, skips or
deselections. The unchanged evaluator suite had **43 PASS** in the initial
run. Together these provide final passing coverage of **334 distinct cases**;
this is not a claim that one later invocation reran all 334. The prospective
qualification suite itself contains **23 cases**, including seven added checks
for author identity, independent-review separation and immutable runtime-map
admission. The earlier unverified 96-case summary is not used as evidence.

These are source-contract, artificial-receipt and arithmetic checks, never real
or prospective semantic model outputs. YAML parsed; all five inherited
installation/model/firewall step objects and the entire model environment
remain unchanged. New prospective inference is **NOT_RUN** until the frozen
corpus, two independent labels and final manifest exist. The corpus author’s
technical review is not one of those independent label reviews.

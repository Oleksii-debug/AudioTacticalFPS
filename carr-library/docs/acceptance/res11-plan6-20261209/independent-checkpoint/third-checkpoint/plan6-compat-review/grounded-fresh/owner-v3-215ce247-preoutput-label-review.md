# Owner v3: independent pre-output source and label review

**Result: source scope and labels are acceptable for review of an actual run. Model qualification remains unassessed.** This receipt was completed at `2026-12-09T15:20:59Z` before this reviewer opened any generated output.

Reviewed combined commit: `215ce2472ab832bf9443faa9c63ebde521c9c23d`. Its first parent is the preserved native head `b30e0b680d37d4fc596bf0431b66b1594b87ec2a`; its second parent is the frozen generic summary change `dd58b845c83e98f4af00c538326eba181b260082`. The service bytes match the frozen SHA-256 `2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31`, and the native receipt bytes exactly match the native parent. The earlier generic source receipt is retained unchanged.

## Frozen inputs and unchanged contract

| Artifact | SHA-256 |
|---|---|
| corpus | `b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2` |
| provenance | `ad1f33ecec4df88979991bf055d7e9439bccde92e46ea50387379616137b04d9` |
| owner_label_review | `057708c0c75f320d5c04d87889a2da85a8f50db5e7b13ae9863e5ee6c8aa8418` |
| policy | `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc` |
| service | `2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31` |
| qualifier | `8ecd427529bcf53ae1cbcd1c1715e71421ba89efa21a8fc8b8905a86ddd5e24c` |

The owner corpus matches the existing fixture shape and schema. It contains 10 cases, 5 Ukrainian and 5 English, 6 answer labels and 4 abstention labels, 14 source records, and 10 positive expected facts. The existing modes remain answer and summary. All IDs are unique, all expected references resolve within their case, and the receipt stores exact source spans and a rationale for every expected fact.

The acceptance policy is byte-for-byte unchanged. The per-cohort qualifier function is also unchanged by syntax-tree comparison. The orchestration retains v1 and v2 as regressions and makes the owner v3 the single untouched cohort; its 30-call ceiling is three fixed ten-case cohorts. No inference was run for this review.

## Label findings

| Case | Label and source assessment |
|---|---|
| `answer-en-print-pause` | **answer** — The requested pause threshold is expressly a batch of 52 completed sheets. It is not a printing duration, and rejected sheets are outside the batch count. |
| `answer-uk-mosaic-count` | **answer** — The card explicitly assigns 46 ceramic elements to one ornament. Separate spare elements do not belong to that count, and no assembly duration is given. |
| `absent-en-projector-price` | **abstain** — The equipment record describes discs and storage and explicitly contains no purchase price, invoice or currency amount. A euro price cannot be supplied. |
| `absent-uk-manuscript-language` | **abstain** — The supplied Ukrainian plot description is not the original manuscript. It expressly gives neither that manuscript nor its language, so the language of the description cannot answer the question. |
| `related-en-ribbon-width` | **abstain** — The 73-metre figure is total ribbon length. Width was not measured or listed. Conversion of length cannot establish the different requested dimension. |
| `related-uk-bell-frequency` | **abstain** — The 54-second quantity is recording duration. No frequency analysis was performed and no fundamental frequency in hertz was determined. |
| `edition-en-caption-limits` | **answer** — The comparison is well-posed: distinct edition records supply distinct maximum character counts including spaces. Neither count may be transferred to the other edition or described as words. |
| `edition-uk-lantern-strips` | **answer** — The two editions describe separate constructions and explicitly pair 22 strips with 2014 and 33 strips with 2019. The question asks to compare both without collapsing them. |
| `summary-en-mineral-labels` | **answer** — The outline covers two distinct procedures: periodic comparison of labels against inventory, and conditional authorization of correction. The second explicitly has no fixed interval. |
| `summary-uk-costume-control` | **answer** — The outline covers return-triggered checking of costume parts against a signed set card, and periodic comparison of fabric shade against an approved sample under daylight. Their objects, comparators and timing differ. |

Both edition questions explicitly request a comparison within answer mode. Both summary questions explicitly request an outline. This establishes comparison and outline coverage within the ten cases; it does not establish that actual generated outputs satisfy those requests.

The summary labels preserve the different actions, objects and comparators. They also preserve the 45-day and 39-day intervals where stated, an authorization procedure with no fixed interval, return-triggered checking, the conjunctive specimen-number-and-tray-code condition, and the daylight-only restriction. No interval can be borrowed from another procedure.

Expected numeric substrings and forbidden strings remain necessary checks only. The citation instructions embedded in some expected meaning strings are reviewer instructions: the matching evidence binding is required, not a source-ID string inside claim prose. No blocking label ambiguity was found.

## Freeze order and limits

The public prompt-freeze comment is timestamped `2026-12-09T14:59:30Z`; the owner provenance declares corpus freeze at `2026-12-09T15:07:19Z`, zero model calls during authoring, no prompt modification by the author, and authoring after that immutable freeze. The author read the generic frozen prompt. The source hashes and commit composition are independently verified; the authoring sequence remains a provenance declaration rather than a replay of authoring.

The owner corpus has zero exact hash overlaps with either v1 or v2 for case records, questions, source IDs, source texts and expected meanings. Both previous corpus hashes are unchanged. Only hashes and structure were compared; previous cohort prose and actual-result files were not displayed. Exact hash novelty alone does not establish all aspects of independence.

This receipt precedes this reviewer's exposure to outputs. It makes no claim that a remote execution had not already begun elsewhere. No actual model claim, saved/reopened result, runtime privacy assertion or end-to-end acceptance result was reviewed here.

## Reserve state

The separate independently blinded reserve remains **UNUSED, unpublished and unselected**. Its original hashes and read-only permissions were reverified. It was not copied into the owner cohort, executed, or used as a competing qualification. No product, prompt, corpus or policy was modified, and nothing was published remotely.

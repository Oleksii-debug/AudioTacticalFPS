# Plan 6: independent missing-only abstention review

## Decision

Scoped ACCEPT of the missing-only abstention contract in the existing owner's
change. No material source-authentication or answer-coverage defect was found.
This review does not certify semantic model quality, close D12, or close Plan 6.

The reviewed owner commit is `c840f76beaaa95a290c632bd0f876661af0930f4`, based on
exact PR #3668 head `0aabd47d669eb08b510648dc3fe7056c9815f007`.
The reviewed `local_answers.py` SHA-256 is
`7e4f35f25d1ec18e906837881851e83b5ad7acb88529855bda782fb3dba346a1`.
The owner checkout was only read. It remained clean after this review.

## Why the narrower decoder preserves the existing contract

An assessment item describes a requested component, not a required inventory of
every selected source. The unchanged parser requires an abstention to contain at
least one insufficient component, no claims, and the localized fixed reason. It
does not require supported components to appear in an abstention checklist.
Coverage of every assessed component by claims applies to answers.

The common prompt suffix applies to both answer and summary modes in both
languages. It requires the complete question to be checked against every excerpt
before choosing status, says to retain only genuinely insufficient requested
parts for abstention, prohibits relabelling a supported part insufficient, and
retains complete requested-part coverage for an answer. Historical mixed
checklists remain parser-compatible.

AST comparisons against the exact base confirm that `_parse`,
`_parse_stored_draft`, `generate_research`, `prepare_research`, `research_spans`,
`research_request`, `render_research`, `save_research`, and `_revalidate` are
unchanged. Full source authentication is independent of which requested parts
appear in an abstention assessment.

## Distinct regression and observed result

The existing owner's added tests use one source. The supplemental test here
adds a genuine two-part question: a supported duration and an absent measured
temperature value. Its missing-only checklist contains only the unavailable
temperature component. The supported duration source is deliberately the
secondary original, not the saved note's primary anchor.

All four combinations of English/Ukrainian and answer/summary pass against the
exact owner source: **4 passed, 0 failed, 0 skipped**. The test verifies both
originals remain in the request, both authenticated quotations render, immutable
saved references retain both original evidence records, and deleting the omitted
secondary original makes reopening fail. There is exactly one synthetic
transport call per case, including save and reopen. The production source hash
was unchanged throughout execution.

The same four checks also pass against the original base. This confirms that
missing-only abstention already satisfies the existing parser and persistence
contract; the fix does not require changing those truth conditions.

## Minimal contribution and evidence

`two-source-regression.patch` adds 49 test lines and no production code. It was
checked with `git apply --check` against the reviewed owner commit and applies
cleanly. Its SHA-256 is
`792398c0a9adcbcf66a4075800d627c4cb1da0fa9169ddb22c3eea6ccbf21894`.
It has not been applied to the owner's checkout, committed, or published.

The accompanying `independent-two-source-review.json` records hashes, contract
checks, and scope. `independent-two-source-tests.xml` is the final owner-source
JUnit result; `baseline-two-source-tests.xml` records the baseline check.
`run_independent_source_review.py` reproduces the owner-source execution using
the available project virtual environment and records the loaded module path.

Earlier `before-tests.xml` is retained as a preliminary development trace. Four
failures in that first attempt were test scaffolding errors (using a nonexistent
`SavedEvidence.references` attribute) and are not product failures. The final
test reads immutable references through the existing snapshot decoder. The
other initial failure was the expected absence of `const:false` in the old
schema. Do not treat the preliminary trace as a model-quality result.

## Limits

No model weights were loaded and no model inference was performed. Synthetic
transport checks cannot determine whether a real model chooses correct
sufficiency labels or generates complete supported answers. The existing actual
campaign failures stay retained and unresolved until the corrected public source
passes the required original, exposed-regression, and independent new-cohort
quality checks. No external metadata was changed during this review.

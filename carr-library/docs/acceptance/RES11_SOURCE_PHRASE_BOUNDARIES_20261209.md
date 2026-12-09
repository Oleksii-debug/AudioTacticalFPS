# Plan 6: source phrase boundaries, development candidate

Status: **development correction; actual-model quality NOT_RUN**. This continues
the existing PR #3652 from exact `b150ed467eb089052532aebd58e7695b360a7a9a`.
It does not close D12-B or replace any retained failed execution.

## Structural defect and fixed hypothesis

The current source phrase extractor collects content-word offsets from an entire
semantic window. Its two-, three- and four-word spans can therefore cross sentence
or paragraph boundaries. For example, `Copper cools. Glass shatters.` supplies
`cools. Glass` as if it were one source concept. A short query can be admitted
solely by that artificial adjacency, even when every within-sentence phrase has
insufficient similarity.

The one declared correction is to remove source phrase candidates that cross the
same punctuation/paragraph boundary grammar already used by search presentation:
terminal `. ! ? 。 ！ ？`, optional closing quote/bracket, then whitespace, or a
blank line (including CRLF). A mechanical single-letter-initial guard preserves
`J. Smith`, `U.S. Navy` and `Ph.D. thesis` without abbreviation vocabulary.
Source bytes and offsets stay exact. Query phrases stay unchanged;
no query concept can disappear as a side effect of sentence splitting. No
per-sentence singleton or other new candidate is added. Every surviving source
phrase is therefore an exact member of the previous source phrase set, in its
previous relative order. The existing whole-source singleton case is retained.

This is a deterministic representation correction, not a threshold experiment or
an entailment claim. Independent maximum matching within one authorized window
is retained. Requiring one-to-one matching is deliberately outside this change:
overlapping query bigrams can legitimately share one compressed source phrase.

The grammar is deliberately simple, based on search presentation. Decimal dots,
initials and unspaced dotted identifiers are not boundaries. A period after a
multi-letter word followed by whitespace can also be an abbreviation; this
candidate can remove such source phrases (for example `Dr. Smith`).
Recall loss must be measured by the unchanged real-model gates. The patch does
not claim language-aware sentence segmentation or remove this limitation by
adding corpus-specific abbreviation vocabulary.

## Fixed constraints and evaluation order

All numeric profiles remain fixed: catalog hit `.25`, query `.435`, coverage `.30`;
explicit selected-edition hit `.25`, query `.25`, coverage `.21`. Model, tokenizer,
normalization, native batches, authorized locators, caches, phrase/count limits,
ranking, citations and fallback routing remain unchanged. The phrase protocol is
versioned, so old receipts cannot silently describe the changed representation.

First verify the controlled defect and the complete existing 29-module source
gate. The controlled vectors establish only that the forbidden adjacency cannot
admit a query; they do not estimate MiniLM relevance, recall or false positives.
Then the ordinary approved model must execute the pre-existing calibration and
all exposed regression cohorts. Preserve all first outputs and failures. The
frozen independent acceptance thresholds, source bytes, labels and explicit
selections must remain byte-identical.

The old P3 384-decision equality replay is historical evidence for the old
representation. A changed representation must not be described as the same P3
behavior or approved by replacing those predictions. The existing automatic
workflow still contains that historical equality prerequisite and is not, by
itself, a qualification protocol for this successor. Before publication that
would launch inference, the execution owner must declare the successor campaign
on the same PR, preserving the old replay and all old failures. A new untouched
cohort may be authored only after the actual successor source is publicly frozen;
none is authored or read by this implementation lane.

The source change alone makes no claim that the 27 observed b150 false positives
are caused by boundary-spanning phrases or that they are fixed. The original
b150 FPR failures and D12-B **IN_PROGRESS** remain authoritative until genuine
acceptance of the exact successor.

## Completed source validation

The exact existing workflow list of **29 complete source modules passed 1,641
cases, zero failures or skips** with the strict runner. This includes all 1,628
previous cases and 13 new boundary regressions. The ordinary catalog and explicit
selected-edition regressions both reproduce the original false admission before
the change and reject it afterwards. A real SQLite cache populated with the old
phrase representation cannot restore the removed admission. Contiguous positive
phrases, wrapped single newlines, decimal numbers, initials, internal original
text, query requirements, cancellation and all existing limits remain covered.

The [source review](res11-source-phrase-boundaries-20261209/review.json) binds the
exact protected Git objects, numeric policies, dependency versions and log hashes.
The [complete final log](res11-source-phrase-boundaries-20261209/source-validation.log)
and initial regression/dependency failures remain alongside it. Local execution
used Python 3.12 with the declared pinned dependencies; native Windows/Python 3.11
and actual-model acceptance remain pending.

## Independent source review before public freeze

The review identified two missing explicit separators in the first source
candidate: U+2029 PARAGRAPH SEPARATOR and ideographic/fullwidth `。！？` without
following whitespace. Synthetic inspection reproduced cross-boundary source
phrases for all four. The follow-up source correction recognizes these explicit
separators directly; the ASCII punctuation, initial, decimal and wrapped-newline
rules are unchanged. The complete concept-coverage module now passes **43 cases,
zero failures/skips**, including ordinary catalog and selected-edition rejection
for the Unicode separators. This is still source evidence, before actual-model
qualification.

# Plan 6: independent generated-schema and native-grammar review

## Decision and identity

**ACCEPT_SCOPED** of the existing external owner's correction at
`c840f76beaaa95a290c632bd0f876661af0930f4`, based on
`0aabd47d669eb08b510648dc3fe7056c9815f007`.
The correction and exhaustive proof belong to that owner. This lane reviewed
and independently exercised them without editing the external checkout,
publishing a duplicate, or making remote writes.

Only `carr-library/src/carr_library/research/local_answers.py` and
`carr-library/tests/research/test_local_answers.py` change: 93 insertions and
4 deletions. Runtime changes are confined to `research_prompt` and
`research_schema`. The detailed JSON records exact source hashes.

## Correctness and preserved controls

Generated answers retain a nonempty all-true assessment. Generated abstentions
now require a nonempty all-false assessment. The shared prompt suffix requires
checking every requested part against every excerpt before choosing status,
retaining only genuinely insufficient requested parts for abstention, never
relabelling supported parts false, and retaining complete requested-part
coverage for answers. Assessments concern requirements, not an inventory of
sources.

Eight protected parser, source, request, rendering, generation and persistence
functions are AST-identical to the base. Historical mixed abstentions remain
accepted by the independent parser. Full selected-source authority and answer
coverage remain unchanged. All 51 prior test functions remain; 50 are unchanged,
and the sole changed prior assertion now expects abstention `const:false`.
Four new functions add 21 parameterized cases. Owner logs report 174 focused
passes and 22 of 22 complete strict source suites passing; this lane did not
repeat those full suites.

## Native proof and independent observation

The copied `owner-native-proof-c840f76.json` is the owner's original report,
not a report authored by this lane. Its 4,080 schema/native cases and 2,040
parser cases cover every boolean checklist combination of lengths 1 through 8
in English and Ukrainian. Pinned llama.cpp b6000 commit is
`4762ad7316dcdec20016ab5985fb46a27902204d`. This lane checked the current/baseline
source, native harness/executable and seven upstream source hashes against the
reported values and confirmed the upstream checkout was clean.

This lane independently ran 26 further cases through the owner-built native
converter/matcher and current parser: 13 per language, all expected results.
Valid all-true answers and all-false abstentions pass. Contradictory status,
empty/scalar/foreign-ID forms fail. Mixed legacy abstentions are rejected by
the new generation grammar but accepted by the unchanged parser. A structurally
valid answer omitting assessed coverage passes grammar and is rejected by the
parser, confirming that application validation remains independently active.

`independent-native26-tool-stdout.json` preserves the exact successful checker
stdout from retained tool result chunk `ac2f05`, exit 0. It is an aggregate
checker result, not retained per-case native subprocess output. It was copied
verbatim from that original tool result, not rebuilt from a later summary.
No tests were rerun to prepare these files. The initial import-only attempt
failed because the bootstrap directory was missing from PYTHONPATH; the
recorded successful attempt included the existing project directory.

The declared 32-source / 256-span schema measured 6,386 UTF-8 bytes against the
unchanged 65,536-byte cap. Prompt sizes were English answer 4,126, English
summary 3,337, Ukrainian answer 4,164, Ukrainian summary 3,375 bytes, also
within the unchanged 65,536-byte cap.

## Remaining acceptance

The native binary was hash/source reviewed and independently exercised, but
not independently rebuilt. No model was loaded or called. Grammar and parser
checks do not establish semantic sufficiency, complete answers or preservation
of generated claim meaning. Existing actual campaign failures remain retained;
fresh frozen independent model qualification and exact final-candidate
integration/native evidence remain separate obligations before Plan 6 DONE.

At the last live read during this review, PR #3668 was open and draft at
`0aabd47d669eb08b510648dc3fe7056c9815f007`; the reviewed correction was not yet on
that ref. This is an observation at review time, not an assertion about later
publication. Consume the existing owner's published correction and preserve
its attribution.

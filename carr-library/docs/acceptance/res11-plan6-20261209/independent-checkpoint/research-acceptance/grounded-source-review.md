# Plan 6: independent source review of the existing local answer action

Status: **structural source review complete; both original actual qualifications
remain FAIL**. The subsequent complete output review is recorded in
`grounded-qwen-first-two-review.md` and its adjacent JSON/raw-evidence receipts.
This document does not mark the whole plan or final application release complete.

## Exact source

The reviewed public candidate is `ba8bb59d11e42362b1d7cc5772fc5ee2b1cdd7b7`
in [PR #3668](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3668).
Its repository tree `edf619cdbb6b52eac289549a492134fb63a8e146` is identical to
the locally tested correction `a4fcf2973aa0e0c6dabfc5ef6ce062c48e6cec46`.
The only changes from first qualification source
`49ed4464d3b2f5d360dd6f8375e8948adb39630e` are the existing research UI action
and its focused regression tests. No second answer core or UI is introduced.

The service, source-reference codec, saved-evidence reader, backup validation,
actual-model harness, frozen corpus and policy, workflow and native harness are
byte-identical across those candidates. Exact hashes are recorded in the
adjacent `grounded-source-review.json`.

## Source authority and recovery

`prepare_research` authenticates the explicitly selected visible topic. It
does not search or transmit other libraries automatically. Every selected
original excerpt is checked again before and after generation and before
publication. Input budgets refuse an oversized selection instead of silently
discarding sources. Research notes are excluded from `research_request`.

Generation uses the existing local profile store, library-owned request ledger
and exact one-call `LOCAL_ONLY` approval with zero remote spending. The model
supplies proposed prose and opaque evidence keys. Original quotations,
locators, edition/revision identities and raw-source hashes come from the
authenticated source anchors. The displayed and saved note explicitly says
that authentic citations do not establish the correctness of generated prose.

The version-2 snapshot stores separate immutable references to every cited
source. The first source remains the primary contiguous quotation; secondary
editions are not appended to that quotation. Ordinary notebook loading and
backup validation verify reference membership, checksum, anchors, historical
metadata and original bytes. Focused source tests reject corrupt/deleted
secondary originals and removed/changed source records, including after
restore. Editing the ordinary note text does not remove these reference
checks. Legacy snapshot bytes remain unchanged.

## Late Stop correction

The original UI accepted a completed prepare/generate callback after Stop.
It could open another modal and queue `run_job`, which intentionally clears
the shared cancellation event. Two regression cases reproduced this behavior
on the original source before the fix.

The corrected existing action uses an identity and checks cancellation before
continuations and after modal reentry, before queuing the next stage. A new
explicit action cannot revive an old callback by clearing the shared event.
Already committed save receipts remain visible after late Stop; the shared
desktop job runner is unchanged.

Local verification: **49 passed**, including **10 new cases** for queued
prepare/generate completion, a replacement action clearing Stop, Stop and
reentry in profile/consent/review, and a committed save receipt. These tests
use the real library/evidence/provider-ledger contracts with synthetic model
transport. They are not native Windows or model-inference evidence.

## Original requirement and case coverage

Authority: `UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md`, V3-08. The separate independently
frozen policy is commit `332438ff09fcf07301f5888c3065b4d17c3ef49a`.

| Requirement | Existing implementation or frozen qualification |
| --- | --- |
| Source-grounded UK/EN answer | One present-answer case in each language, with a specific fact and original citation. |
| Abstention when evidence is missing | One absent-fact and one related-but-answerless case in each language. Reasons also need independent review for invented answers. |
| Correct source attribution | Edition cases require each value/year to remain paired with its own source. Every actual claim must be reviewed separately. |
| Source-grounded summary | Two-source UK/EN summaries must preserve both procedures and intervals without inventing actions, cost or measurements. |
| Comparisons and outlines | Existing ordinary comparison and authenticated topic-outline/export APIs remain available. No new enum is required solely by the wording of V3-08. |
| Exact originals and distinct generated reasoning | The model cannot supply trusted citation fields; rendering and persistence use authenticated original anchors and explicit generated-prose labels. |
| Durable selected-source evidence | All-source snapshot, ordinary reopen and backup/restore checks; no new model call during recovery. |
| Cancellation and usable native controls | Fixed-source contracts plus the current Windows native bilingual qualification, with its synthetic transport stated explicitly. |

The separate root-authored G01-G14 pack is supplementary coverage mapping.
It is not a requirement for a duplicate actual-model run. Its extra arithmetic
and unresolved-conflict examples are not represented as measured outcomes of
the ten-case corpus. The old duplicate `grounded_answers.py` proposal is not
part of this integration.

## Actual findings and remaining acceptance evidence

The structural review accepted the original-source and cancellation boundaries
after the late-Stop correction. Actual execution then exposed a product protocol
failure: some otherwise supported answer proposals omitted the mandatory empty
`reason` field and were rejected. Two requested-Ukrainian abstention reasons
were English. These failures remain recorded; correct raw facts do not waive
them. The canonical owner is preparing the strict schema/language correction.
The separate optional-reason local experiment was not selected or published.

Any subsequent acceptance still requires the following evidence:

- Every actual generated claim, extra assertion and abstention reason agrees
  with its cited exact source and the frozen expected facts.
- Requests contain only the selected source text and question; expected labels,
  private notes and other workspace material are absent.
- Source identities, hashes and offsets remain exact, original bytes remain
  unchanged, and saved/restored drafts retain every cited reference.
- Native results qualify the fixed UI source, not just its older predecessor.

The first qualification run is
[48316633074](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48316633074).
Its old-source native artifact `16294290271` was downloaded and its uploaded
ZIP digest verified. Both languages passed native dialogs/focus, consent,
save/reopen and cooperative Stop; 222 dynamic menu registration contracts also
passed. This is historical native evidence, not proof of the later callback
fix. It explicitly reports synthetic model transport, no physical keyboard and
no NVDA execution.

The fixed-source automatic run is
[48319489701](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319489701).
No additional CI was started by this reviewer. The fixed-source run completed
446 source contracts across 19 suites and native event-driven UK/EN checks, but
its model qualification failed: 6 of 10 cases passed the automatic checks; the
first run had 7 of 10. Complete actual claim adjudication and original evidence are now recorded
in the adjacent first-two-run review. Earlier failures remain visible. Neither the
prompt nor the frozen labels may be adjusted to fit exposed outputs without a
fresh independently authored, untouched qualification cohort.

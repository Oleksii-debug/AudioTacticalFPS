# RES-04: native selected-span voice qualification

## Current two-dialog scope frozen before native output

Current product base: `28566a50e693da09ad904914237901c017399ab5`. It includes
the source-qualified selected-language implementation from #3854, received at
`73ee5d9afdf0ede0a9edee54b412f4e98b298ac5`. No production file is changed by
this qualifier. Its branch is `res-finish/span-language-nvda-38fb-20261210`.

The outstanding distinct scope is actual EN/UK NVDA/eSpeak on the new two-dialog
route. The existing ordinary native producers #3844 (`a3bb25d0d9893ff217d3b824cda612fb31980b42`)
and #3849 (`e1db9cb952323dd1c3d367c1099274ba41170f13`) already cover its keyboard
and persistence semantics without NVDA speech. Their original results will be
consumed separately; this adds no competing product implementation or synthesis
campaign. The previous one-dialog run remains pinned to its historical source.

| Current additional obligation | Frozen evidence requirement |
| --- | --- |
| Voice-dialog cancellation | Retain the original Escape, fresh Ctrl+S-completed status and baseline-byte equality. |
| Language-dialog cancellation | Reopen the ordinary saved project to establish a fresh status, select the same concrete voice, choose its declared language, Escape, then ordinary Ctrl+S and exact baseline bytes. No partial voice annotation may survive. |
| Explicit language review | The actual second chooser must list the localized project-language option followed by exactly the selected installed voice's declared languages. Choose a fixed declared code using native keys. |
| Actual language speech | Add one fresh, causally linked NVDA/eSpeak assertion for the exact focused language list item. All 33 prior speech assertions remain, now 34 required in total. |
| Save and native reopen | Require the fixed code in nested span-record version 2, the unchanged original/default voice/project language, and the exact native manager row including that code. |
| Removal and reopen | Require return to the exact baseline bytes and the original actual NVDA removed-state assertion. |
| Independent artifact replay | Validate all seven postimages, including `span-language-cancelled.json`, and replay all three exact native/generated/synth choice bindings from the original transcript. |

All original ownership, source-origin, pinned dependency, director, favorite,
audio and clean NVDA shutdown gates remain required. Speech still has a
12-second bound, voice discovery 30 seconds and the full journey 300 seconds.
The exact-label/causal-link comparison admits only synth whitespace changes;
all other 31 speech predicates are unchanged. The new targeted source module
has **18 passing cases**, including cancellation serialization, v1/v2 and
fixed-language refusal counterexamples, and exact language speech binding.
Native execution of this current two-dialog NVDA source is **NOT_RUN** at
this freeze. No current UI, physical/manual or acoustic acceptance is inferred
from an older composition.

## Historical one-dialog scope

Product base: `59d92dd721e6c7c7152bad87e57087c3a350e45f`, the receiver containing
the five qualified #3821 postimages. This qualifier addresses the original
V3-04 selected-text voice workflow. The implementation and source tests were
already received; this is its missing native assignment/removal acceptance.

| Required observation | Evidence |
| --- | --- |
| Exact literal source | Owned authored text includes a supplementary Unicode character and CRLF; immutable text and its digest remain unchanged. |
| Native selected word | Actual owned OS Home/Right/Shift+Right keys select `selected`; both native offsets and exact original-source offsets are recorded. No programmatic selection or assignment. |
| Explicit concrete local voice | Actual native chooser lists installed SAPI5 voices. The approved token is concrete, available and distinct from the default alias. This does not claim voice synthesis. |
| Cancel | Escape is followed by ordinary Ctrl+S and a fresh actual localized save-completed status. Only then are saved bytes retained and required to equal the baseline, so unintended in-memory annotations cannot hide behind an old file. |
| Assign and save | Native approval and Ctrl+S produce a version-5 source-bound annotation for only the selected word; the default voice remains unchanged. |
| Reopen | The saved-project native chooser reopens the project. Its actual manager lists the exact persisted source range and concrete voice. |
| Remove and reopen | Native removal and Ctrl+S restore the baseline bytes. After another native reopen, the manager reports no remaining overrides. |
| Accessibility | Six additional fresh actual NVDA/eSpeak speech assertions cover source, assignment action, voice selection, manager, persisted assignment and removed-state message in each product UI locale. |
| Integrity and cleanup | All existing source-origin, pinned runtime, original director/favorite, owned input, WASAPI and cleanup gates remain required; six saved postimages are independently validated. |

The opt-in probe flag is `--journey director --span-voices`. Existing default
research and director journeys remain unchanged. The new branch-only workflow
runs English and Ukrainian on the existing Windows 2022/pinned NVDA fixture.
It uses the original 30-second voice-discovery wait and 300-second overall
director limit. No old acceptance assertion is removed or weakened.

## Historical execution status

The initial source freeze was NOT_RUN. The first exact publication was
`2edb153a49ee28a594225aa9ed133559f68e6645`, run `48501530663`, attempt 1.
Its Ukrainian job `148996743958` and English job `148996744535` are **FAIL**.
The English archive `16381192559` is 11,066,232 bytes, 49 CRC-valid entries,
SHA-256 `826ca8abf59b29513426d9b626ddb86cff813dc0ad9c9558fd645a3b32410401`.
Both failures have the same token-whitespace cause and secondary 15-second
forced NVDA teardown. Both original archives and full failure metadata are
retained independently. No failed result is promoted by offline interpretation.

The corrected one-dialog run `48503704325`, exact
`7639542f68dc8b1920bab1ff22b1a63df11adc69`, remains a separate historical
composition and was queued when this current-language source was prepared.

Source contracts distinguish malformed or recomputed-hash receipts, native
UTF-16 offsets versus source offsets, silent default-voice changes, cancelled
mutation, failed removal and missing saved artifacts. They are source tests,
not evidence that a native action occurred.

Local preflight on Python 3.12.16: all 16 selected source modules plus the
existing Windows audio-session CLI contract passed, **521 tests, zero failures,
errors, skips, expected failures or unexpected successes**. This includes the
11 new span evidence/fixture cases. YAML and all embedded Python parsed;
`git diff --check` passed. Windows executes its own pinned Python 3.11 gate.

Independent review identified the need to serialize after Escape before
retaining the cancellation postimage. The qualifier now requires that ordinary
native save and its fresh completed status. The exact Ukrainian status is
checked against the product caption; the source contract also checks Save and
completion precede the cancellation artifact. This changes neither the
discovery/deadline limits nor the six required speech assertions.
After this review correction, all 11 targeted source cases passed again with
zero failures, errors or skips; both changed Python files compiled and
`git diff --check` passed.

## First native failure and bounded correction

The original Ukrainian archive `16381490548` is 11,336,265 bytes and contains
49 CRC-valid entries. Independently recomputed SHA-256:
`97dd25a09b808188fd97d01bf38ad7e63548d03e43ceea321089324188f304de`.
The original 521 source cases passed. The report retains 680 completed checks,
the original 27 director/favorite speech assertions and the first two new
span assertions. Native selection mapped UTF-16 offsets 10–18 to source 9–17.
Escape followed by actual Ctrl+S preserved baseline bytes exactly.

The next 12-second speech assertion failed on the concrete voice identifier.
The exact generated/native label was
`Microsoft David Desktop — en-US — sapi5:a4a21a4d14ca43b3714c2898`.
Actual eSpeak event 1567 is causally linked to generated event 1563 through
utterance 556, with identical focus and owned process identities. Its text was
`Microsoft David Desktop — en-US — sapi 5:a 4a 21a 4d 14ca 43b 3714c 2898`.
NVDA inserted whitespace into the alphanumeric token, so the qualifier's raw
substring condition did not match. The secondary owned NVDA shutdown timeout
after 15 seconds and forced termination remain part of that failed result.
Assignment/save/reopen/removal and their remaining speech checks were not
reached; this failure does not establish a product defect or complete acceptance.

Before a successor run, only the two token-containing choice assertions use
an exact causal comparison. The native/generated label stays exact. A fresh
generated event must link explicitly to an actual eSpeak event with the same
NVDA PID, product PID, native list-item handle, name and complete focus record.
The utterance index, source ordering and monotonic timestamps are checked.
The linked synth text must contain precisely the same non-whitespace characters
in the same order and case. There is no substring, punctuation replacement,
case folding, event-proximity or generated-only fallback. The workflow replays
this proof from the original transcript and binds the expected label to the
saved voice/assignment evidence.

The other 31 speech assertions keep their prior predicates. All 33 assertions,
the 12-second speech bound, 30-second discovery bound, 300-second journey bound,
source-origin, native cleanup and actual audio gates remain required. Five
additional source cases reject missing links, wrong owners/focus, stale or
reordered events, modified identifiers and altered receipts. The targeted
16-case module and compilation pass; no product file is changed.

This qualifier performs no model acquisition or production voice synthesis.
Physical keyboard use, human listening, independent pronunciation quality,
whole Plan 2, common-candidate release and final installation remain outside
its claim. No final application package is built or installed.

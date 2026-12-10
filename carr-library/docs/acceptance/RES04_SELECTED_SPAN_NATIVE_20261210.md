# RES-04: native selected-span voice qualification

## Scope frozen before native output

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

## Current execution status

The initial source freeze was NOT_RUN. The first exact publication was
`2edb153a49ee28a594225aa9ed133559f68e6645`, run `48501530663`, attempt 1.
Its Ukrainian job `148996743958` is **FAIL**; its English job
`148996744535` is pending at this correction freeze. No original failed result
is promoted by an offline interpretation or an unchanged rerun.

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

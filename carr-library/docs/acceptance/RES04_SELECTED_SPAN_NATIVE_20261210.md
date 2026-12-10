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

Native selected-span execution: **NOT_RUN at this source freeze**. The next step
is root review and one exact branch publication/qualification, followed by
inspection of both original locale receipts. Do not retry an unexplained
failure to obtain a green result.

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

This qualifier performs no model acquisition or production voice synthesis.
Physical keyboard use, human listening, independent pronunciation quality,
whole Plan 2, common-candidate release and final installation remain outside
its claim. No final application package is built or installed.

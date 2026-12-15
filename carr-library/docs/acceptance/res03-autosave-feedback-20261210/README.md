# Preserve focused Studio feedback during autosave

## Observed problem and correction

The actual selected-word Piper route at `a4391c701c182f54ae72801f5188d9e955b16264`
completed all nine English native cases, four productions and five real synthesis
calls. The Ukrainian route assigned the correct selected voice, but both UIA and
MSAA read the subsequent background-recovery success notice instead of the
focused assignment confirmation. The native status itself had first matched the
required complete confirmation. See the [original primary job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48500862079/job/148994532648)
and the two exact JSON reports extracted from its printed output here. This was
an autosave presentation race, not a Unicode truncation or synthesis failure.

The production correction leaves a currently focused status readout intact after
a successful background save. The real managed save or recovery write still
executes. Failure messages and the instruction to use Save As for an unsaved
external output destination remain visible. No timer, native observer, renderer,
voice-registration rule or acceptance predicate was changed.

## Reproduction and bounded source acceptance

| Source | Complete local result |
| --- | --- |
| Exact old receiver `0a27535ed3462455407383178e911982316f3bf9` | 4 failures, 6 passes: both locales fail for saved and newly managed projects |
| Guard on the old receiver | Four complete relevant modules: 172 passes, zero failures/errors/skips |
| Guard composed on receiver `d69b282dd1be2d18eea4307e28b15b382bac2e45`, including #3854 selected-language review | Six complete modules: 197 passes, zero failures/errors/skips; 29 subtests counted separately |

The new cases use actual saved projects, managed saves, recovery files and
independent reopen/recover. They prove that preserving focused feedback does not
skip persistence or change the original source or voice assignment. They also
prove that an unfocused status still reports success, an actual competing
recovery file still reports refusal and remains unchanged, and an unsaved
external destination still requires Save As. The status/choice controls are
explicitly controlled test surfaces; these source tests are not native UIA or
NVDA acceptance.

Two preliminary local runs contained an incorrect `studio_text` argument order
in six new control assertions. Their original logs and JUnit are retained as
`initial-test-helper-error*`; they are not attributed to the product. After
correcting those test assertions, the same exact old production source was
re-executed to preserve the genuine four-failure baseline above.

## Receiving and native acceptance

The current receiving composition retains #3854's additional selected-language
dialog, new confirmation caption and legacy record compatibility. The existing
#3856 native owner must consume this correction together with that language
review and rerun the original complete confirmation criterion unchanged. The
earlier English PASS and Ukrainian FAIL remain attached to their exact source.

The branch-only workflow executes six complete source modules on Windows and
Linux and must be removed before product integration. Source acceptance does
not promote the full Plan 2, physical keyboard/NVDA, independent listening,
common release candidate or final installed package gates.

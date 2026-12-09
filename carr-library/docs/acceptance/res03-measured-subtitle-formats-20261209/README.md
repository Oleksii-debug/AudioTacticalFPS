# RES-03 — Measured Studio WebVTT and LRC exports

## Original requirement and scope

`UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md`, **V3-04, second original bullet**, requests
synchronized LRC/SRT/VTT and a text/audio position map where timing is reliable.
The received production at `54e6d3ab3e253afae12063f768c1f546d968acae` emitted SRT
only. This change completes that software route through the existing renderer,
completion receipt, Book export, publication reader and backup allowlist.

This is one part of original Plan 2. D03-A/B/C and D04-A already have their
separate release-control evidence. D04-B/C still require the authorized physical
recording/playback and complete keyboard/NVDA/listening workflow. Source caption
tests do not satisfy those conditions or close the entire production plan.

## Resulting behavior

Every new completed render includes `subtitles.srt`, `subtitles.vtt` and
`subtitles.lrc`. The existing `subtitles` result remains the SRT path; the added
`subtitle_files` mapping identifies every accepted format. All three files have
ordinary size/SHA256 entries in the same completion manifest and receive the
same final source, input, inventory and durable-publication checks.

WebVTT uses the existing positive SRT millisecond intervals, with decimal
points and escaped literal markup. Very short positive intervals retain the
existing outward-rounding rule, whose boundary error is below one millisecond.
The [WebVTT specification](https://www.w3.org/TR/2026/CRD-webvtt1-20260520/)
defines the format and literal cue-text escapes. The tests use the actual
selected FFmpeg demuxers and subtitle encoder independently of our writer.

LRC contains measured line starts rounded down to centiseconds. It does not
encode end times or word alignment. Its minute field grows beyond 59 minutes.
To prevent source punctuation becoming LRC timing or enhanced-karaoke tokens,
ASCII square and angle brackets become fullwidth punctuation in this display
derivative. Physical line breaks are flattened, as in the existing SRT path.
The exact original role, text, source identity and frame bounds remain in the
unchanged saved plan and `timeline.json`. Basic LRC's coarse timebase cannot
distinguish starts less than one centisecond apart; it is not sample-accurate
editing interchange or qualification of every external player.

The serializer first counts and hashes the UTF-8 output one cue at a time,
checks the explicit 128 MiB per-file limit and reserves its exact disk bytes.
It then streams into the existing private production stage and checks the
same admitted byte count and hash. Stop is polled during both passes and around
the flush. No output is reported complete before the existing directory
publication succeeds. No voice/model call is made to create either derivative.

## Saved projects, retained audio and backups

Only the completed-export recipe gains `subtitle_formats_revision=1`. Typed
project serialization, original source hashes and all synthesis/DSP/chapter
cache recipes stay unchanged. Genuine historical SRT-only completions remain
readable. A new versioned receipt requires both additional files; missing,
changed or unsupported-revision artifacts fail verification. A stripped
revision cannot satisfy the newly computed versioned render identity.

Book exports copy the two new files through the existing independently hashed
file inventory. Both the standalone Studio and complete-library backup paths
reuse the existing bounded `audio/renders/<64hex>/` allowlist, now including
LRC. The first complete-library test correctly exposed its missing suffix;
that initial failure is retained separately from the corrected result.

A genuine compatibility probe rendered using exact archived baseline sources,
then loaded that original saved plan with the changed runtime. It used zero
new synthesis calls, retained all 28 cache files byte for byte, left the old
completed directory and saved plan unchanged, and reproduced every shared
audio/timeline/SRT byte in the new output. Only WebVTT/LRC and the new completion
receipt were added. Both historical and new publication-source readbacks passed.

## Evidence and remaining checks

The eight complete local modules passed **1,256 collected test cases**, with
zero failures, errors or skips. There were also **19 successful unittest
subtests**, all in `test_production.py`: its log reports 35 cases and 19
subtests, while its JUnit suite `tests` attribute reports 54 units. The total
of 1,275 JUnit units is not a count of distinct collected test cases.

`local-acceptance.json` records exact input blobs, runtime, commands, complete
module results and their raw JUnit/log hashes. The `evidence` directory preserves
the terminal local receipts, the genuine baseline/current compatibility reports,
and the initial backup failure. The first interrupted aggregate run has no
terminal XML and is not counted as a pass. An earlier new-suite failure was a
test assertion assuming an existing `reused` result key; the corrected oracle
checks actual same-output identity, unchanged hashes and synthesis-call count.

The existing `res03-receiver-book-batch-completion.yml` gate also selects the
new suite and affected production/publication modules on Windows and Linux.
Its new branch trigger is `resonance/res03-measured-subtitle-formats-20261209`.
It keeps every previous Book selector, records actual selected FFmpeg identities,
retains the new suite's XML and rejects skipped/failed/error cases. It installs
test dependencies only. Actual remote CI, native UI/NVDA, physical recording,
real speech/model quality and final application installation have separate
results; this local report does not claim them.

Existing donor comparison: open PR 143 has measured LRC/CUE interchange
(`audio/interchange.py` blob `ec3bd75949e3e952c085020b38d90241401ddcd8`). Its
measured-start boundary informed this adaptation. PR 169 uses the alternate
`studio/publishing.py` architecture and was not copied into the current product.

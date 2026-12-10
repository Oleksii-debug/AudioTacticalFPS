# RES-03 — Clipboard and current-reader session controls

## Original requirement and current scope

Original Plan 2, V3-04 bullet 4 explicitly includes clipboard reading, tray
controls and global reading keys. The receiver had current reading copies,
live speech, a player and application shortcuts, but no received owner for
these three actions. This component ports the existing current-owner #143
implementation at `8ce99f8ea8110e591468afdde6dcb9aed92ecd48` into receiver
`34a75d83ccba8037bb561078485613889b5c62fb`.

The original inventory remains in
[PLAN_2_ORIGINAL_WORKFLOW_INVENTORY.md](../../PLAN_2_ORIGINAL_WORKFLOW_INVENTORY.md)
and its JSON. All four original V3-04 bullets and all three original V3-05
bullets are retained, in order. Original requirements and older donor-only
features are distinct. Accepted caption, graphic EQ and metadata/cover
components have their own exact source/CI/integration records. The original
gate hold and reverb damping/pre-delay or licensed-convolution clauses remain
explicitly PARTIAL. The whole Plan 2 and physical D04 gates are unchanged.

## User route

File → Read clipboard as a reading copy captures Unicode text exactly once.
It closes the native clipboard before opening the current narration editor.
The current 8 MiB UTF-8 editing bound rejects empty, nontext, NUL, malformed
Unicode and oversized captures. There is no clipboard polling, automatic
speech or clipboard modification. Existing library/topic/closing guards are
checked on both sides of capture and remain attached to the editor.

The project starts unsaved, with no claimed library quotation location or
original file path. Its original snapshot is the exact captured text. The
existing editor owns Save, revisions, pronunciation and Read current copy
aloud. Native line-ending presentation may differ; the original snapshot
remains unchanged and existing native-to-source selection mapping remains
authoritative. The semantic command is `reading.clipboard`, with no new
default shortcut. It is registered before shared command discovery so one
menu item has one stable command, and existing keymaps keep their owners.

The current Read aloud window exposes Tray and session hotkeys. Everything
starts disabled and nothing is persisted for another application launch.
In Windows the user can explicitly enable a tray icon, global combinations,
or both for this reader. Show brings that window forward without starting
speech. Pause/resume and Stop use the existing reader callbacks, current
SpeechSession, executor, player, source authority and resource limits.

The current reader's sequence Pause rule is shared by its native controls and
the tray. It includes a pause requested while the existing worker prepares
the next utterance or while playback moves between utterances; the old donor's
more restricted player-only rule does not replace newer behavior.

English and Ukrainian control names, status, instructions and validation
messages are available. The UI offers an explicit Apply boundary, independent
tray/global-key opt-ins, unassigned empty fields, and Disable / retry cleanup.

## Ownership and cleanup

Only one current reader owns these controls within a running wx application.
Its captured dialog, player and executor must remain identical. Every
configuration has a revocable generation. A tray menu additionally captures
the current reading session and source; an old menu cannot affect a different
active session. A changed application keymap revokes conflicting global
dispatch without rewriting that keymap.

The native adapter calls User32 RegisterHotKey with a real hidden child window,
positive process-unique IDs and no-repeat. It creates no keyboard hook or
additional synthesis/playback owner. IDs are never wrapped or reused; an
attempt beyond the application ceiling is refused before registration. A
partial collision releases only the keys actually acquired by that attempt.
The boundaries follow the documented
[RegisterHotKey contract](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey).

Disabling revokes dispatch before native cleanup. An uncertain unregistration
or tray removal keeps its exact owner and prevents a replacement from silently
claiming success. Normal reader Close stops and releases its current audio
owner, then requires native control cleanup before destroying the window. A
refusal leaves an actionable retry instead of reporting closure.

Unexpected native reader destruction first latches the reader inactive and
cancels the existing session. Late worker callbacks avoid deleted widgets.
The existing audio cleanup mechanism retains the same future, player, PCM and
resource leases until the worker and output handle are quiescent; it does not
write a fictional completed cursor. The GUI event handles GUI-owned teardown,
while retained audio cleanup performs no widget access. A destroyed native
key receiver with uncertain cleanup remains blocked instead of granting a new
session. The tray uses the documented delayed
[TaskBarIcon destruction contract](https://docs.wxpython.org/wx.adv.TaskBarIcon.html).

## Local qualification

The exact final portable selection completed **539 distinct collected cases
across 12 complete modules: 0 failures, 0 errors, 0 skips**. The suite includes
the current narration, live speech, editor, delayed playback intent, automatic
language routing, focus handling, productivity and legacy command/keymap tests,
in addition to the received clipboard/session component. Assertions use the
real current service objects where relevant; controlled native peers do not
stand in for actual Windows acceptance.

Meaningful new boundaries include one-shot Unicode capture and release after
exceptions; byte versus character limits; stale library/topic capture;
application and OS key collisions; partial setup and failed release;
legal native ID exhaustion; deleted-control poisoning; old menu/configuration
callbacks; normal Close cleanup refusal; and unexpected native deletion both
during a real worker and after its result is queued. A held output handle keeps
the actual PCM until release is confirmed. No new synthesis/model provider is
used by this feature.

The earlier eight-module receipt is 289 PASS. The extended audit is 566 PASS
and one explicit existing Windows-only keyboard-dialog skip. Both raw receipts
are retained. The final portable selection was then executed independently
after rebasing onto the accepted metadata receiver. Review then removed five
extra terminal blank lines only; before/after hashes and identical parsed ASTs
are recorded, and the original executed source/test trees and raw receipts are
retained. No semantic test rerun is attributed to that cosmetic change. These
runs overlap and are not summed. The Windows-only case is not represented as a Linux PASS.

[local-acceptance.json](local-acceptance.json) binds the source/test/script
trees, workflow blob, all 42 selected source/runtime inputs, actual local
runtime, exact module counts, original donor blobs and eight evidence
files. Each evidence file has its byte count and SHA-256. The independent
22-file metadata postmerge readback is included for the inventory update.

## Required Windows qualification

The scoped source-only workflow is
`.github/workflows/res03-receiver-reader-session.yml`, branch
`resonance/res03-reader-session-20261209`. It runs the same 12 complete modules
on Ubuntu and Windows, with strict zero failure/error/skip XML admission.
Windows uses the existing locked dependencies and separately verified pinned
FFmpeg runtime. It does not build or install the application.

The actual Windows probe must run in both English and Ukrainian. It uses real
wx windows, native clipboard, the existing clipboard menu/editor/Read aloud
route, tray icon/menu, User32 registration/collision/unregistration and posted
WM_HOTKEY notifications. The clipboard fixture includes CRLF, emoji and a
combining mark. The actual editor selection must reach the actual current
live reader at exactly the corresponding source offsets; the saved original
must remain unchanged. The probe verifies imported source bytes against the
exact committed head before and after the scenario.

Pause/resume/Stop use an authored deterministic PCM fixture through the real
SpeechSession and current WavePlayer, with controlled device progress and an
actual held file handle. This observes current ownership and routing without
another SAPI or model call. Show starts from an actually minimized modal window through its ordinary
native system-menu route, so a lost notification cannot pass merely because
the reader was already visible. The standard minimize control is available
on the current reader; the same active modal owner must be restored. Both
actual tray-menu events and registered hotkey notifications must act on the
same current owner. Stale callbacks, normal Close and forced native deletion
must settle the exact registrations and resources.

The probe reuses the already received `metadata_native_probe_support.py`
owned-modal teardown and its actual nested-modal negative control. A failure
unwinds its innermost owned dialog first, preserving the original error;
it does not end a suspended parent modal loop. Native cleanup refusal remains
a failure under the bounded probe process.

The first actual Windows run is retained below; its native scenario failed
and the bounded correction still requires exact CI qualification before
expected-head integration. Physical key presses, NVDA task completion, physical devices and
independent listening are **NOT_RUN** here. Successful programmatic Windows
events must not be relabelled as those physical acceptance results.

## Current receiver composition before first CI

Receiver `5da1b11e9ba3a4df44fb364b3de38dea73b914ce` received #3769 while this
component awaited publication. All 13 previously reviewed material paths
except the native probe remain byte-identical to `866998f6`. The current
narration editor now hands its exact captured `pending_text` to the live reader.
The native probe maps its emoji/CRLF selection against that retained text,
keeping this new source-fidelity rule; no received product code was overwritten.

The first full 539-case local composition returned **538 PASS and one actual
resource-admission timeout**. The managed-voice fixture requested563,090,432
bytes and the separate /tmp volume lacked the real free-space reserve. No
heavy work began. The original XML and log remain in `evidence/`.

Only the complete affected live_speech module was re-executed: **71 PASS,
0 failure/error/skip**, on a uniquely owned fixture directory on a separate
volume with4,769,828,864 actual free bytes. The real broker, request and limits
were unchanged. The70 overlapping successful cases are not added to539;
there is no claim of a single clean full539-case composed local run. The
next exact remote Windows/Linux run must pass all539 target cases and both
actual Windows native locales after the correction described below. `composition-5da.json` retains the exact
postimage carry, failure and targeted re-execution identities.

The original independent no-blocker review is retained as
`evidence/independent-review-866998.json`, SHA-256
`89e1bccf8bdf077a2ff2cc03c52c38d23efabe745bd46e83d61874c14189b197`.

## First actual CI failure and native minimization correction

Run `48432094783` tested exact head `ca564b4dd6a3e7c8cf5e1a6a7c61f5ef3bac75fd`.
The full selection passed **539 distinct cases on Linux and 539 on Windows**,
with zero failure/error/skip on each. Both original GitHub artifact ZIPs are
retained byte-for-byte in `evidence/ci-first-*-original.zip`, with the original
GitHub metadata, SHA-256 digests, CRC validation and exact tree identities.

Actual English native clipboard capture, exact editor-to-reader selection,
session settings, tray installation and real hotkey registration/collision
checks ran successfully. The scenario then called `Hide()` on the modal
reader. On wxMSW that exits `ShowModal`; the existing reader correctly
completed its normal close and destroyed its native peer. The later Show
assertion therefore accessed a deleted dialog. The original failure log is
retained; Ukrainian was not reached. This is not a native PASS.

The current reader previously lacked the ordinary minimize window style.
The correction adds `wx.MINIMIZE_BOX`, exposing the standard titlebar/system
menu route. The existing Show action already calls `Iconize(False)` before
raising the same owned dialog. The probe now posts the ordinary native
minimize system command, confirms that the actual same reader remains live,
modal and minimized, and requires the registered Show command to restore it
without synthesis or owner replacement. Abort cleanup restores only a live
minimized owner. The posted system command is explicitly a controlled seam;
it does not claim a physical keyboard trial.

The two complete affected local modules passed **104 distinct cases** after
the correction. Source parsing and product/probe diff checks passed. The
full exact remote selection and both actual native locales remain required;
none of the earlier native assertions or resource limits were removed.

Primary wx references: [TopLevelWindow minimize/restore API](https://docs.wxpython.org/wx.TopLevelWindow.html)
and [the Windows dialog implementation](https://github.com/wxWidgets/wxWidgets/blob/master/src/msw/dialog.cpp).

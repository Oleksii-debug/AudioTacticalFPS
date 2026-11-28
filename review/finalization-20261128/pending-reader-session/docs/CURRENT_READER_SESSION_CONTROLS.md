# Current clipboard, tray and session keys

## Clipboard reading

File → Read clipboard as a reading copy captures Unicode text once after an
explicit command. The native clipboard is closed immediately after capture,
including failure. Empty, invalid and larger-than-8-MiB text is refused under
the current narration editor's UTF-8 limit.

The snapshot opens the existing narration editor as an unsaved Clipboard
reading copy. It has no library quotation location and does not claim to be a
verified original document. Existing Save, pronunciation preview, speech
preparation and Read current copy aloud remain available. Capturing the
clipboard never edits it or starts speech. There is no clipboard monitor.

The main command has stable ID `reading.clipboard`, no default shortcut, and
uses the existing keyboard preferences and command discovery.

## One explicitly selected reader

The current Read aloud dialog exposes Tray and session hotkeys. Everything is
off initially and nothing is saved for the next process launch. Windows native
builds can enable a tray icon and choose independent Show, Pause/resume and
Stop combinations for this reader.

Keys require Ctrl plus Alt or Shift and a letter, digit or F1–F11. The current
application/reader keymap and native editing/system reservations remain
protected. A conflicting OS registration refuses the selection and releases
only this attempt's actual acquired keys.

The tray and keys call the same existing LiveReadingDialog callbacks, player,
SpeechSession and executor. Show only brings the reader forward. Pause/resume
requires the actual native player's ready playing/paused state and no pending
reader worker; resume keeps the existing source revalidation. Stop retains the
existing worker, file and device cleanup flow.

Only one reader owns session controls per running application. A tray popup
also captures the exact reading session and source identity, so an older popup
cannot control a different session later. Global hotkey IDs are positive,
unique for the process, never reused, and registered with native no-repeat.

## Lifetime and cleanup

Disabling revokes dispatch before attempting native cleanup. Normal reader
close unregisters keys and removes the tray before destroying the reader.
A native cleanup refusal keeps the exact owner and blocks replacement; closing
the reader again retries cleanup. A lost native receiver cannot silently grant
a new session, even when the OS might have removed its key registrations.

Native reader destruction first latches controls inactive. Its existing audio
cleanup owner remains responsible for worker/device settlement; session native
cleanup is deferred on the GUI loop. Late callbacks never reopen a player or
touch the closed reader.

No system keyboard hook, new synthesis engine, second playback controller,
background clipboard reader or additional executor is introduced.

## Qualification

Portable tests cover current clipboard ownership/refusal, stale library
capture, explicit options, key conflicts, callback generation, partial native
setup rollback, uncertain release and poisoned deleted-peer behavior.

The Windows probe uses the actual clipboard menu/editor, real current SAPI
rendering, native tray icon, RegisterHotKey/UnregisterHotKey, posted WM_HOTKEY,
OS collision checks, native settings, normal close and forced native reader
destruction. It controls only authored fixture input, the existing editor's
on_ready observer and PCM device progress with the real synthesized file held.

Posted native notifications and control events are automation evidence.
Physical key presses, physical output/listening and NVDA are NOT_RUN unless a
separate acceptance record says otherwise. Exact source/installed package and
test evidence is required for the final composed head.

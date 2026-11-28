# Live reading from an exact source or editable reading copy

Open **Read aloud from this source** in the Reading Desk (`Ctrl+Alt+R`), or
**Read aloud** in the editable reading-copy window. Refresh local voices, then
choose a voice explicitly. The current voice registry and its configured local
engines are reused; opening a reader never downloads a model or selects an
unavailable replacement voice.

## Reading and navigation

The range selector supports selected text, text from the cursor, the current
word, line, punctuation-delimited sentence, paragraph, current source location,
and the whole book from its first location. Whole-book reading loads one source
location at a time and skips empty locations. Sentence boundaries are a
punctuation navigation aid; they are not a claim about linguistic segmentation
for all languages.

**Prepare first excerpt** synthesizes a single bounded utterance without
starting an audio output device. **Read aloud** prepares and plays successive
utterances. The highlighted range identifies the exact source text for the
utterance. No word timing is inferred from elapsed time. Native control offsets
are verified against their actual text prefixes, including supplementary
Unicode characters and Windows line endings.

The existing shared player supplies pause/resume, seek and device selection.
Pause and precise seeking require its native Windows backend. **Where am I?**
shows the source location, utterance range, measured duration and the player's
reported position accuracy. Voice-native synthesis rate, pitch and volume are
enabled only when the chosen voice advertises those controls; they do not
silently substitute a different voice. Independent playback speed and pitch use the existing prepared-audio path
without changing the voice-native settings.

## Extra pauses between spoken units

The **Sentence pause**, **Paragraph pause** and **Section pause** fields accept
whole milliseconds from 0 to 30000. Zero adds no silence. These timings add
silence to the voice's own natural delivery; they do not ask a provider to
interpret markup or change the source text.

Sentence boundaries follow visible punctuation. ASCII periods inside numbers
or domains, such as `3.14` and `example.org`, stay within their source unit;
closing quotes remain attached. Chinese and Japanese full stops and question
or exclamation marks can delimit units without spaces. This is a deterministic
reading aid, not a language or sentence-analysis claim.

Two logical line breaks mark a paragraph. A form feed or three or more logical
line breaks marks a section. Whole-book reading also uses the section pause
before moving to another selected source location. A section setting takes
precedence over a paragraph setting, and a paragraph over a sentence setting,
including when the more specific value is zero. A standalone selection has no
extra trailing pause after its final text.

The prepared PCM retains the original speech samples and adds silence rounded
to the nearest sample frame, with half frames rounded upward. The status reports
the added frame count. Independent playback speed changes the duration of both
speech and inserted silence; the requested milliseconds describe the original
prepared audio.

The current preparation time and temporary-audio allowances also cover explicit
pause preparation. Stop retains the last completed text cursor, including when
it interrupts a pause. **Restore saved text cursor** restores the saved pause
values passively; it does not activate the saved voice or start reading. Reading
copies use this same live-reader route, while their original text and revision
history remain unchanged.

## Lifetime, cancellation and source integrity

One reader owns one background worker and at most one temporary PCM utterance.
Synthesis uses the existing resource broker, engine supervision and process
ownership. The source is checked before and after rendering. The selected
engine identity must remain unchanged for the session. The existing shared
media coordinator prevents conflicting narration/recording activity.

Before Play, a background worker revalidates the source and prepared PCM digest.
The existing immutable payload reader stays open across any media-coordinator
delay until the player releases its handle. Windows writers and renames are
excluded for this interval; changed POSIX payload metadata prevents both
handoff and a completed-cursor acknowledgement. A valid WAV header alone never
authorizes replacement audio to stand for the rendered source utterance.

The text cursor advances only after the player reports completion and releases
its audio handle. Stopping an unfinished utterance keeps its starting position
so resume can repeat it. Closing waits for pending synthesis and playback
owners before deleting temporary audio. A failed pause does not discard the
completion observer. A failed audio-handle release keeps the dialog and PCM
available for an explicit retry.

Original library text is read-only. Unsaved edits in a reading copy are spoken
as that independent copy and never borrow the original's verified source
location. Opening or speaking a source does not approve OCR or create quotation
evidence.

## Durable cursor and complete backup

`reading-speech.json` stores at most one resume row per library edition, with
the exact revision, source location, text digest, text length and completed
cursor. Independent reading copies are keyed by their text digest. The sidecar
contains no source text or PCM. Its bounded schema is validated before writes;
invalid or inaccessible existing state is not silently reset.

The existing reading-position store also remembers the current page. Restoring
a speech cursor requires that exact source text and location. A changed
revision never receives an old cursor automatically, and restoring a row does
not activate its historical voice or start playback.

Complete backup includes this typed sidecar, verifies each bound location
against the copied immutable database, and restores the bytes without retaining
links to the old library. Historical positions can be backed up without being
retargeted to an active revision. Temporary utterance PCM is not a backup input.

## Manual and clipboard text

Choose **Reading → Manual or clipboard text...**. If the current desktop has no
Reading menu, the same command appears in File. You can type or paste text
manually, or choose **Paste current clipboard into manual text**. Nothing is
spoken when this window opens. **Open text in the current reader** opens the
existing reader; choose a local voice and then **Read aloud** or **Prepare first
excerpt** there.

This entry is temporary. It does not create a book, an editable reading copy, a
quotation source, clipboard history, or a saved text cursor. It does not borrow
the open book's location or reading position. The temporary reader's **Restore
saved text cursor** action is disabled. Closing the reader releases its
temporary audio through the same existing speech and playback owners. To keep
an editable text project deliberately, use **New reading copy** or **Import text
as a reading copy** instead.

Text is limited to two million Unicode characters. On Windows, explicit
clipboard capture accepts only Unicode text and checks the native memory-block
size before copying it. Oversized, malformed, unavailable or busy clipboard
data is reported without silently truncating it. Capture runs on the existing
desktop worker. Closing the entry cancels delivery; a Windows clipboard call
already in progress must finish before its borrowed handle can be released.

**Watch clipboard changes for this session** starts off. Enabling it stages a
candidate in a separate read-only preview. It does not replace the chosen text,
open a reader, speak, or save the candidate. Choose **Use the staged clipboard
candidate** explicitly, then open the reader. Turning watching off revokes
pending automatic delivery. The setting is not retained after the window
closes. Manual entry remains available on platforms without Windows clipboard
capture.

## Session tray and global reading controls

Each reader offers two independent choices, both off initially:

- **Enable system tray reading controls for this session** creates a tray menu
  for that exact reader: Show, Read, Pause or resume, Stop, and Close. The
  adjacent **Minimize reader with tray controls** button becomes available only
  while its tray icon is installed. Show restores the same reader window.
- **Enable global reading keys for this session** registers the following
  Windows keys. A conflicting registration is refused and any keys admitted
  for that failed attempt are released; an existing application's key is not
  replaced.

| Global key | Current-reader action |
| --- | --- |
| Ctrl+Alt+F8 | Show the current reader |
| Ctrl+Alt+F9 | Read the selected range with the explicitly selected voice |
| Ctrl+Alt+F10 | Pause or resume current playback |
| Ctrl+Alt+F11 | Stop current reading and release its audio |

F12 is not used because [Windows reserves it for a debugger](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey).
Global keys do not
select a replacement voice or start reading when enabled. Read and resume keep
the reader's current source checks. Show, Pause, Stop, Close, and disabling
owned controls remain usable to recover or stop the current window after
source access changes; resuming from Pause still requires the existing source
check. Closing or destroying the reader revokes its callbacks and releases only
the hotkeys and tray control that it owns. These options are session-only and
do not change the ordinary application shortcut map.

## Explicit voice favorites and language defaults

After refreshing the current local voice list, use these four native actions:

- **Add selected voice to favorites** marks the current voice; the same button
  becomes **Remove selected voice from favorites** for an existing favorite.
- **Save selected voice for this language** stores the current, available voice
  identity for the language code shown in the reader.
- **Use saved voice for this language** selects only an unchanged, currently
  available match. A missing or changed voice is reported; no substitute is
  chosen.
- **Clear saved voice for this language** removes that explicit language choice.

Refreshing the voice list may select your previously saved matching language
voice, but never starts speech. A saved preference does not install an engine,
grant voice-cloning consent, or authorize a remote service. Explicit favorite
or language-default edits use the current library's guarded preference writer;
temporary clipboard text and its cursor are not included. Unused preferences
keep the previous saved format. Explicit preferences use
**carr-live-reading/2**, and complete backup restores them as passive settings:
restoring them does not activate a voice or start playback.

The separate native desktop-control probe,
**windows_live_desktop_controls_smoke.py**, exercises the current desktop,
temporary input modal, actual Unicode clipboard, native hotkey registration and
tray APIs, and selected SAPI PCM preparation. Its command events are automated;
physical keyboard use, listening, and manual NVDA remain separate
qualification. The existing live-reader probe and its original checks remain
required.

## Executed acceptance and remaining qualification

In earlier acceptance, before the current additions, a focused Linux/Python
3.12.14 run passed all 80 cases in
`tests/reader/test_live_speech.py`, `tests/ui/test_live_reading.py`, and
`tests/storage/test_live_reading_backup.py`, without skips. It exercised actual
resource reservations, files, workers, immutable source libraries, full
backup/restore and synthetic PCM, plus simulated character/UTF-16 native
boundaries. The prepared-audio handoff tests use actual changed PCM files and
verify that they cannot advance the completed cursor. An earlier nine-suite
regression run also passed all 269 cases across reading controls, keybindings,
draft saving and complete reader/Studio backup. These counts overlap. Those
tests do not qualify real local voices or an audio device. These historical
results do not qualify the current additions; use the exact composed commit's
Actions results and receiving records for current acceptance.

`scripts/windows_live_reading_smoke.py` is a required installed/native probe in
the main, audio and full-bundle lanes. It uses actual wx controls and an
explicitly selected installed SAPI voice to prepare measured PCM, verifies
Unicode source highlights, focus, stop, durable resume and modal cleanup. A
probe is accepted only when the exact composed source executes successfully;
adding it to a workflow is not a passing result. Physical listening, manual
NVDA and language-specific voice quality remain separately reported evidence.

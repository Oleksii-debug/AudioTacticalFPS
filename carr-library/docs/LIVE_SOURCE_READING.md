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

With the local `language-identification` component available, choose a default
voice, then open **Automatic language voices** and select one installed voice
per additional language for this reader window. At each utterance boundary,
the reader uses the locally identified language if that language has an
explicit voice assignment. Short or uncertain excerpts use the default voice.
A confidently identified language without an assigned voice stops preparation
and asks for an explicit voice choice or for automatic switching to be turned
off. It is not silently synthesized in another language. The prepared excerpt
status shows the language sent to the voice engine. A sentence split by the
engine's size limit keeps its selected language across the remaining fragments.
Individual words within an utterance use the selected utterance voice.
[LangID](https://github.com/saffsd/langid.py)

The existing shared player supplies pause/resume, seek and device selection.
Pause and precise seeking require its native Windows backend. **Where am I?**
shows the source location, utterance range, measured duration and the player's
reported position accuracy. Voice-native synthesis rate, pitch and volume are
enabled only when the chosen voice advertises those controls; they do not
silently substitute a different voice. Independent playback speed, pitch,
volume and pan use the shared local playback processor. They prepare a separate
PCM derivative while retaining the original utterance and its exact text range.
After time stretching, the position status explicitly reports an estimated
source-time mapping; it does not claim measured word timestamps.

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

A source-authority or PCM-validation failure prevents a later completion
callback from advancing that utterance's cursor. Preparing, pinning and releasing
an utterance share one operation lock; a queued completion cannot dispose a
file while its preparation or verification is still running. Stop and Close
retain the cleanup path even after validation has failed.

Completed playback releases its utterance and saves the cursor on the existing
reader worker. Retained-file or database checks therefore do not run in the UI
timer callback. Stop remains available while those checks finish, and a stale
session callback cannot restart automatic reading.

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

The same source-authority guard is checked before reading retained positions
and at the final atomic publication boundary. Revocation while a cursor save
is being encoded, staged or flushed leaves the previous saved position intact.
A normal Stop still saves the last completed cursor. Once atomic publication
succeeds, a later revocation does not relabel that committed save as a failure.

The existing reading-position store also remembers the current page. Restoring
a speech cursor requires that exact source text and location. A changed
revision never receives an old cursor automatically, and restoring a row does
not activate its historical voice or start playback.

Complete backup includes this typed sidecar, verifies each bound location
against the copied immutable database, and restores the bytes without retaining
links to the old library. Historical positions can be backed up without being
retargeted to an active revision. Temporary utterance PCM is not a backup input.

## Executed acceptance and remaining qualification

Current acceptance belongs to the exact source revision and results recorded
in [the shared status register](WORK_STATUS_UK.md) or its linked PR. Historical
test totals do not qualify a newer reader. The source regression suites cover
actual resource reservations, files, workers, immutable libraries, backup and
restore, synthetic PCM, and simulated character/UTF-16 native boundaries.
Changed PCM, revoked source authority and delayed completion callbacks must
leave the last accepted cursor intact.

`tests/e2e/test_reader_local_speech_resume.py` additionally imports an original
TXT file, checks a separate number/unit speech derivative, renders actual
nonzero Flite PCM through the existing FFmpeg adapter, saves a completed cursor
and bookmark, reopens the library and continues from that exact source position.
It requires an available local FFmpeg build with Flite. The test explicitly
acknowledges completion; it does not claim physical playback or voice quality.

`scripts/windows_live_reading_smoke.py` is a required installed/native probe in
the main, audio and full-bundle lanes. It uses actual wx controls and an
explicitly selected installed SAPI voice to prepare measured PCM, verifies
Unicode source highlights, focus, stop, durable resume and modal cleanup. A
probe is accepted only when the exact composed source executes successfully;
adding it to a workflow is not a passing result. Physical listening, manual
NVDA and language-specific voice quality remain separately reported evidence.

The source-only Windows gate also reuses the native appearance and speech-text
preparation probes with explicit `CARR_UI_SOURCE_OVERRIDE=1`. This mode checks
the exact checkout paths and leaves their default installed-package assertions
unchanged. It installs test dependencies and the pinned audio runtime, without
building or installing the application. Passing this gate is source/native
evidence; clean installation, SAPI 4 compatibility, selected neural voices and
manual NVDA acceptance remain separate requirements.

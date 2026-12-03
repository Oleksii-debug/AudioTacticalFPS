# Supplied local transcription integration

## Implemented boundary

The existing desktop now exposes **Tools → Local speech transcription** through command
`transcription.local`. This is a neutral supervisor for the owner's supplied
worker protocol, `supplied-whisper-v43-hardened-1`. It is not another ASR engine.
The public repository contains no supplied private worker, private recording,
transcript, model weights, virtual environment or executable runtime.

The dialog accepts explicitly selected files or folders and a reviewed local
runtime manifest. It exposes the protocol's seventeen typed settings, including
language detection or selection, transcription or English translation, model,
device, precision, beam size, parallel files, VAD, grouping and TXT/SRT/VTT/JSON.
Preparing and starting are separate actions. Preparation captures an exact
selection into independently owned input files and freezes settings; later files
appearing in a selected folder are not silently adopted.

## Connect the original V4.3 delivery

For an already installed **standalone** Python/dependency/model package, the
transcription window's **Prepare supplied Whisper...** action now selects the
original private V4.3 worker and the existing installation folder. It finds
Python and complete local models, shows an explicit preview, and prepares a new
private folder after rights and language declarations. The source stays
unchanged. The first-party preparer and receipt bridge are the existing ones;
no private source, dependency or model is downloaded or redistributed.

This bounded route rejects copied virtual environments (`pyvenv.cfg`), links,
external Python paths and executable `.pth` startup hooks. It is not an installer
for every supplied environment. A complete compatible dependency pack and local
model must already exist; no approved automatic ASR dependency acquisition is
claimed. The copied interpreter's locations are inspected without recognition.
The manifest and a separate private receipt retain exact identities and the
owner's verbatim provenance under a personal noncommercial preparation profile.
The resulting status is `PREPARED_NOT_EXECUTED`, with inference and model quality
`NOT_RUN`. The window selects the resulting manifest; an optional persistent
registration still uses **Local engine profiles**. Preparing a model is not a
real ASR or native Windows/NVDA acceptance result.

For the reviewed 37,974-byte original source, use `scripts/prepare_supplied_asr.py`
to write a private `supplied_v43.py` next to a private copy of
`scripts/supplied_asr_v43_bridge.py`. The prepared file has SHA-256
`992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08`.
Select the bridge as the worker in the existing local runtime manifest, with
the original-model inventory, interpreter and both files pinned. This path
reuses the supplied inference implementation and its formats. The bridge
binds results to the retained input selection and writes the current completion
receipt. Interrupted individual inputs can restart from the captured audio.
The worker source and model/runtime assets belong in the private installation.

Admission verifies the entire runtime inventory, required model files, accepted
rights/trust flags and declared language/device/task capabilities. Execution uses
the reviewed interpreter with `-B -I` and explicit job arguments. The existing
process termination and project lock contracts are reused. Pause, resume and stop
write only typed protocol controls. Closing the dialog requests cancellation and
waits for the operation to settle before releasing its controls.

Successful process exit and a completed status are insufficient. Completion must
bind the run ID, exact configuration bytes, owned input bytes, immutable settings,
runtime/model identities and every requested output to verified hashes. Output
formats and source coverage must match the selected grouping. A partial export,
changed input/output, missing receipt or nonzero exit remains failed/cancelled.

Saved jobs remain portable: their authoritative definition uses relative owned
paths; original source locations are inert provenance. Reading a previously
accepted transcript after relocation revalidates current saved bytes without
opening the old runtime/model paths or launching an engine. Restart requires a
fresh admitted manifest and derives a new configuration from the relative
definition. Previous execution records are retained in history. Opening a result
for editing creates an existing narration reading copy and preserves the verified
transcript as its source.

## Review spoken words

In **Local speech transcription**, choose a verified TXT output without source
headings and open **Compare expected words**. Paste the exact words planned for
the recording. The report shows likely omissions, substitutions and insertions
in reading order. Case, punctuation and explicit Ukrainian stress marks are
ignored for this comparison. Diacritics such as Slovak accents are preserved.
Listen to the recording to confirm words, pronunciation and stress.

## Recovery and backup

The typed backup producer preserves queued inputs, immutable settings, verified
outputs, receipts and interrupted publication records. Unknown durable files,
escaping paths, unexpected links and inconsistent identities fail visibly. The
standalone worker's actual OS lock is also acquired during snapshot creation.
Restoring does not activate archived runtime paths or external services. See
[the backup contract](SUPPLIED_TRANSCRIPTION_BACKUP.md) for the exact namespace,
transaction rules, exclusions and recovery evidence.

## Actual evidence and its limits

On 2026-11-27 the portable source checks executed:

| Gate | Actual result | Scope |
|---|---:|---|
| Receipt and strict settings | 112 passed, zero skipped | Hashes, paths, settings and output coverage |
| Supervisor with real child processes | 37 passed, zero skipped | Owned capture, failure, stop, restart and relocated reading |
| Typed transcription backup | 27 passed, zero skipped | Real backup/restore, lock contention and recovery records |
| Dialog/session contracts | 22 passed, zero skipped | Typed controls, callbacks, close and reading-copy dispatch |

The process fixture is explicitly synthetic and does not decode audio. The
native Windows probe drives actual installed wx controls with a synthetic
presentation service; its purpose is control naming, types, dispatch and
completion-aware cancellation. Its Windows execution is a separate CI gate.
The source and installed-package workflow gates require all four suites and do
not accept skips or expected failures.

Private worker review and execution evidence are retained separately from this
public code. They do not establish real-model transcription quality, all-language
coverage, native NVDA acceptance, diarization or redistribution clearance. Actual
reviewed runtime/weights, authorized audio, Windows offline execution and quality
assessment remain required for engine qualification. A Python audit boundary is
not a sandbox for native decoder/model code; system-level egress testing remains
part of qualification.

## Work with completed outputs on Windows

In **Tools → Local speech transcription**, review a saved job and choose
**Verify outputs**. **Export verified outputs** copies selected TXT, SRT, VTT
and JSON files to a new folder with a receipt. The export copies the accepted
bytes and uses the stored job and output hashes.

Select a verified output and choose **Edit reading copy** to make corrections
in the existing reading editor. Ctrl+F searches the current text, F3 selects
the next match, and Ctrl+S saves the edited reading project. The accepted
transcript remains available for verification and direct export.

For timed changes, select a verified per-recording JSON output and choose
**Edit timed subtitles**. The separate editor preserves cue identities, accepts
text/time corrections and explicit speaker labels, supports search and bounded
undo/redo, and saves an independent portable project. **Open saved subtitle
project** reopens it without the original runtime. Export writes edited
TXT/SRT/VTT/JSON and an exact file receipt into a new directory. Imported speaker
intervals must bind to the same retained audio hash and duration; mixed cues
preserve every intersecting label. This import is not automatic diarization or
speaker-quality acceptance. See [the editing workflow](TRANSCRIPTION_SUBTITLES_UK.md).

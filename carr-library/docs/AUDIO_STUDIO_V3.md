# Local reading and audio studio

This implementation follows `UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md`. It extends the
existing desktop and command-line entrypoint. Library quotations remain bound
to their original source; narration edits are a separate versioned derivative.
The previous sealed application package is not replaced by this source change.

## Desktop workflow

Open **Audio > Audio Studio** or open the selected book as a narration copy.
The Studio uses named native controls on Script, Preparation, Production and
Playback. Enter text, select an output folder and choose a local voice for lines
that need synthesis. Projects made from selected recordings, music and clips can
render on their own. Preview the production plan, then choose **Render / resume**. Work runs outside
the UI thread. **Pause production** waits for the current audio step to save.
**Continue production** resumes from that checkpoint. Cancel keeps sealed audio
chunks for a later **Render / resume**. Status and errors are
readable text. Ctrl+S saves, Ctrl+Shift+S saves under a new name. Autosave preserves
a recovery draft; an externally changed project file is not silently replaced.

**Literal narration** is the default interpretation. Every source line remains
spoken text, including headings, colons and text such as `[pause 2]`. Imported
book/text copies always start in this mode. Form-feed source separators become
separate source segments while the immutable original retains its exact text.
Choose **Structured production script** explicitly to enable role, pause,
music and output directions. The interpretation is saved in the project and
snapshot. Legacy independent scripts retain their prior script interpretation;
legacy imported source copies open in literal narration mode.

Preparation supports explicit literal pronunciation substitutions, editable
reading text, original/difference views, undo/redo and export of the reading copy.
These edits never approve an OCR quotation or rewrite stored library evidence.

### A local voice and language for selected text

In a literal narration copy, select a complete word or passage in **Script**.
Use Tab to reach **Voice for selected text...**, choose an available local voice,
then review **Language for selected text**. **Project language** follows the
project's default language; a listed language code stays fixed for that selection
when the default changes. The language list comes from that voice's current
local inventory. It does not establish independent pronunciation quality or
enable an unsupported engine capability. Cancelling either review keeps the
existing assignments.

For example, an English narration may retain its English default while a
selected Ukrainian passage uses a configured Ukrainian voice and `uk-UA`.
The immutable original, selected words, and default voice/language remain
unchanged. **Manage selected-text voices...** reads each saved range, voice and
language and removes one or all assignments. Ctrl+S retains the assignments;
ordinary reopen, recovery drafts and audio snapshots preserve them. Old projects
without an explicit selected language retain their original format and continue
to follow the project language. Remove assignments before editing their reading
copy or switching to structured script mode. Selections must use exact original
offsets and cannot cross a source-page boundary or overlap another assignment.

### Speech settings for a selected word or passage

Select the exact word or passage in **Script**, then choose **Speech settings
for selected text...**. The dialog uses its saved voice and language, or the
project voice when no assignment exists. Review the selected text and the
voice's capabilities. Set **Speech rate** and **Speech pitch** from -10 to 10,
and **Speech volume** from 0 to 100 percent, then **Apply speech settings**.
Rate and pitch are the installed engine's native control values; they are not
playback speed or a universal semitone scale. An unavailable control stays
visible but disabled, with its reason in the dialog's readable explanation.

**Reset speech settings** restores rate and pitch to zero and volume to 100
percent. Apply that reset explicitly; Cancel keeps the saved settings. Reset
preserves the assigned voice and language. To adjust an existing assignment,
select the same complete range. A partial overlap requires removing/reviewing
the old range first. The assignment manager also reads the saved rate, pitch
and volume. Ctrl+S, reopen, recovery and audio snapshots retain the settings.

Render uses these controls only for the selected text and reuses unchanged
completed speech. Changing to a voice that cannot honor saved nondefault
controls is refused with an explanation; reset those controls or choose a
supported voice. If a saved voice is no longer installed, its dialog still
allows an explicit Reset before choosing a replacement voice. Its fields remain
disabled, and no unavailable voice is synthesized. The original source and the
project's default voice and language stay unchanged. These controls do not add emotion, timbre or other
capabilities that an installed engine does not advertise.

**Suggest Ukrainian stress** in Preparation uses the existing KX-47 dictionary.
In a structured script, select the spoken words after a role's colon. In a
literal narration, select a passage or review the whole reading copy. The same
dictionary is available from **Prepare speech text** in the Reading Editor.
Review the proposed text before applying. The dictionary keeps manually marked,
ambiguous and unknown forms. A review reads at most 24,000 characters and keeps
punctuation and line breaks. Each Apply is undoable.

**Back up audio project** includes the saved project, recoverable drafts, assets,
cache, generated audio, MIDI and manifests in a checksummed ZIP64 snapshot.
**Restore audio snapshot** verifies a snapshot into a fresh folder and rebinds
the output location. Stop a running render before backing it up. This snapshot
is separate from the research-library backup and from installed model/voice
assets. API keys, executable runtimes and unrelated private files are excluded.

### Scene markers

In Production, open **Edit scene markers**, choose a chapter, and enter the
name and the number of seconds from its start. Add, edit or remove a marker,
then save the project. Undo is available through the Studio draft history.
After rendering, use **Playback chapters and segments** to reach markers
within the measured chapter. All saved markers are recorded in the JSON
timeline. Marker edits reuse the existing audio cache.

## Explicit script directions

Set optional composition details in a scene's music directive. For example,
`[music genre=classical instrumentation=strings key=D mode=minor meter=3/4 intensity=0.5 fade_in=0.3 fade_out=0.3]`.
For a separate WAV cue, use **Generate local audio** and choose
**Music with composition directions**.
The MIDI file carries the selected note score, key, meter and General MIDI
program. Procedural audio provides a tone preview. The fade lengths apply
to the generated WAV. Local model prompts and FluidSynth use the existing
engine profiles.

For a selected local ACE-Step or MusicGen cue, place the script cursor anywhere
in its scene and choose **Scene music description at script cursor** in
Production. Describe the instruments, atmosphere or musical response in one
line of up to 8,000 characters. Clear the field to remove that description.
The named dialog supports ordinary keyboard editing and Cancel. Review the
plan, save the project, then **Render / resume** to generate the changed cue.
Editing a description preserves the scene's selected profile, numeric settings
and spoken lines. Unchanged speech and other music cues retain their verified
cache; the previous completed render remains available.

The same choice is available in a structured directive, for example
`[music engine=ace-step model_manifest=profiles/YOUR_SAVED_PROFILE.json description="Quiet strings answering a distant piano."]`.
Use the exact reference from **Local engine profiles**. The saved plan, music
checkpoint and production recipe retain the description. Procedural and
FluidSynth cues accept their typed composition settings and reject a free-text
description; they do not silently ignore it. The selected model's response to
the description still needs listening review.

Select Structured production script, then define roles before their first spoken line. No arbitrary code, shell command
or FFmpeg filter expression is accepted in a script. Unknown directions fail
with a line number. The current planner is a deterministic script parser;
general natural-language tool planning is not claimed.

```text
[role Narrator voice="sapi5:default" pan=center language=en]
[role Alice voice="sapi5:default" pan=left]
[role Bob voice="sapi5:default" pan=right]
[effect Narrator highpass frequency=80]
[output format=wav sample_rate=48000 stems=true disk_budget_mb=32768]
# First chapter
[music mood=calm tempo=90 gain=0.15 seed=7]
Narrator: This is an original script.
Alice: Hello.
[pause 2]
Bob: Hello again.
[take alternate.wav]
Alice: This line uses the selected local recording.
# Second chapter
Narrator: This chapter has no background music.
```

Replace voice IDs with the IDs shown in the voice list. Distinct roles can use
different installed voices. `[sound door.wav gain=0.5 pan=right]` uses an
explicitly supplied PCM WAV in the project's `assets` folder. A sound asset's
hash participates in the render identity. Unsupported voice-language or
pitch/rate controls fail instead of silently substituting a different engine.

To use a recorded or cloned WAV for one spoken line, place the cursor on the
line in Script and choose **Dialogue take at script cursor** in Production.
Select the local WAV, listen to the selected recording or return to synthesis.
An independent WAV copy is retained in the project's assets folder. The take
stays bound to its line when the project is saved. The line keeps its subtitle
text and role pan, gain and effects. Replacing a WAV reuses the unchanged
verified speech chunks. The timeline identifies the selected asset and its hash.

For a retained dialogue recording, **Dialogue take at script cursor** also offers
**Shape the pitch contour of the selected recording**. Use the existing local
VoiceWorkshop installation and choose semitone offsets for the beginning, middle
and end of the voiced phrase. Praat renders a new WAV take with the original timing.
Save the project to keep the selected take. Confirm the delivery by listening.

**Dialogue language at script cursor** selects a language declared by the
role's installed voice for this line only. To edit the structured script
directly, place `[language uk]` immediately before the spoken line. Restore
the role language by removing the directive. The voice, the words, the
delivery settings and any retained WAV stay in place. On render, a language
outside the chosen engine's capabilities produces an explicit error.

**Dialogue delivery at script cursor** applies a statement, question,
exclamation, dry reply or ironic reply preset to one line. Adjust tempo, pitch,
gain and the pause after that line individually. Settings use the existing
audio effects chain for synthesized and selected recordings. The voice engine
still supplies pronunciation and natural inflection. Pauses remain separate
from the measured subtitle bounds.

**Play rendered dialogue line at script cursor** verifies the current saved
render and plays the line's measured interval once from the WAV master. It
works after reopening the project if its typed script still matches the
completed render. Use **Playback** for the whole scene and **Dialogue take
at script cursor** to audition an individual retained recording.

**Export rendered dialogue line at script cursor** saves those measured mix
frames in a standalone PCM WAV. The clip keeps the master's channel balance,
sample rate and sound under the selected line. For a word check, import that
WAV in Local speech transcription, explicitly choose the line's language and
compare the verified TXT with the expected words. Export accepts a range of
up to 32 MiB of PCM.

Production writes a PCM WAV master, chapter WAV files, separate role/music/effect
stems, SRT with measured line boundaries, chapter metadata, timeline JSON,
checksums and measured peak/loudness. Word timing is not inferred. Compressed
exports depend on codecs in the explicitly installed FFmpeg build. DSP uses
typed numeric presets for EQ, filters, gate, dynamics, denoise, delay and music
ducking. A numerical level measurement does not establish listening quality.

## Local engines and large jobs

In the Production tab, **KX-47 voice profiles and transfer** uses the selected
existing KX-47 installation for local OpenVoice V2. Create a new `.npz` from
one to eight authorized recordings of the same speaker. Each PCM WAV reference
must be between 1.5 and 60 seconds. To transfer that timbre, select a voice
profile and a PCM WAV carrier of up to 600 seconds, then choose a new output
WAV. The carrier provides the words, pronunciation and delivery. The WAV can
be auditioned in Playback or used as a selected dialogue clip. The Studio
reports the processing phase and allows cancellation. The profile contains
the speaker embedding used for conversion. Quality of a professional trained
voice is a separate acceptance step.

From a source checkout, use `python -m carr_library --audio-kx47-enroll REF.wav
--audio-kx47-root LOCAL_FOLDER --audio-output VOICE.npz` or `python -m
carr_library --audio-kx47-transfer SPEECH.wav --audio-kx47-profile VOICE.npz
--audio-kx47-root LOCAL_FOLDER --audio-output TAKE.wav`. The local worker checks
the expected KX-47 script identity and never overwrites an output.

SAPI 5 uses installed Windows voices. The backend also supports reviewed local
Piper and dordiai-voices manifests and eSpeak when installed. On builds containing
FFmpeg's Flite filter, five basic English voices are discoverable. These are not
proof of natural Ukrainian or Slovak speech. When Windows cannot use the
ordinary SAPI 5 inventory, the desktop uses the native COM inventory of locally
installed voices. Legacy SAPI 4 has its own compatibility gate.

**Generate local audio** in Production saves a new WAV and its settings and
checksum. Select an instrumental music engine or a procedural door, click,
chime or noise cue. For ACE-Step and MusicGen, supply a reviewed local manifest
and optionally describe the music. FluidSynth uses a reviewed SoundFont.
Procedural music also saves the score as MIDI. Add the generated WAV through
**Edit chapter clips**. Music generation can resume a matching saved score.

**Saved music and sound effects** is an optional collection inside your saved
library projects. In **Edit chapter clips**, choose a music, sound-effect or
ambience clip and use **Save as favorite**. Enter a name, its rights and license
notice, and its source and credit. You may also select the generated audio's
matching recipe file; the audio checksum must agree. The favorite keeps the
selected duration, trim, gain, balance and fades as a reusable motif. Use
**Save project** to make it available in the library.

In another library project, open **Edit chapter clips**, choose the chapter and
start time, then use **Use saved audio**. Choose the saved selection, review its
full source and rights notice and optional recipe, and explicitly choose to use
it. Studio retains an independent PCM copy in the destination project, with the
same notices and controls. The original source is unchanged. Nothing is imported
or played merely by opening the collection. Source notices describe the original
terms; they do not grant additional rights.

**Remove favorite** removes the chosen favorite from the current project's
collection when you next save. Existing clips and their retained audio remain.
A complete library backup keeps saved favorites and their audio even after the
last corresponding clip is removed. Reopening or restoring the library keeps
the collection usable without following the former computer's output paths.
Standalone projects remain standalone; the shared collection lists saved library
projects.

The procedural music engine produces actual original instrumental PCM and MIDI
from a deterministic score. MusicGen has an optional local adapter with a
checksum-verified model/runtime manifest and a private noncommercial profile;
it never downloads weights automatically. Actual MusicGen inference requires a
separately installed compatible runtime/model. No neural generation result is
claimed by procedural or synthetic tests.

Completed line/scene/music steps are keyed by their source, voice/model/settings,
asset hashes and FFmpeg identity. Valid chunks survive cancellation and restart;
corrupt chunks are quarantined and regenerated. Re-rendering an unchanged scene
reuses verified chunks. A project lock prevents concurrent writers. Long PCM
assembly is disk-backed and switches to RF64 above the RIFF size limit. There
is no ten-minute total-output ceiling. Configurable disk budgets still apply.

## Command line

```powershell
research-library --audio-voices
research-library --audio-script script.txt --audio-preview
research-library --audio-script script.txt --voice "sapi5:default" --audio-output C:\Audio\Project --ffmpeg C:\Tools\ffmpeg.exe
```

The CLI uses the same parser and renderer as the desktop. `--audio-plan` accepts
the versioned JSON plan. Optional `--dordiai-manifest`, or the paired
`--piper-executable` and `--piper-manifest`, select explicitly installed local
engines. No network provider is selected by a local script.

## API connections

**Settings > AI and API connections** manages separate named provider accounts.
Keys live only in Windows Credential Manager; JSON profiles contain opaque
references. Exported profiles omit even those references and require reconnecting.
Opening settings or saving a profile sends nothing. There is no plaintext key
fallback. Changing the destination/model/account requires reconnecting the key.

**Run a reviewed task** can use an explicitly selected OpenAI-compatible text
endpoint or ElevenLabs speech/music/sound-effects endpoint. It reviews the exact
task text, provider, model, output file and estimated USD budget before one call.
The normal mode remains LOCAL ONLY. Loopback services require explicit scope as
well. Request approvals bind exact payload/profile hashes. The transport pins a
validated address, validates TLS, refuses redirects and proxies, and does not
retry. Timeouts retain an uncertain-charge reservation; accounting records
estimates separately from unknown actual billing. A provider's response cannot
execute returned tools or shell commands. API tasks are currently a separate
reviewed workflow, not automatic remote fallback inside local audio rendering.

Reservations are checked before credentials are opened. An interrupted or
uncertain operation blocks another operation ID in that job until explicit
billing reconciliation; a confirmed failure before transmission releases its
cost reservation while retaining the attempt record. Profile removal commits
metadata before removing an unused key, so a failed settings write preserves
the existing account. Cleanup failures are reported without exposing key data.
The transport ignores inherited TLS session-key logging, rechecks cancellation
after connecting and checks an elapsed-time budget during response streaming.
Network cancellation is cooperative; the OS DNS resolver cannot be forcibly
interrupted by these checks.

Official adapter references inspected for this change:

- [ElevenLabs speech](https://elevenlabs.io/docs/api-reference/text-to-speech/convert)
- [ElevenLabs music](https://elevenlabs.io/docs/api-reference/music/compose)
- [ElevenLabs sound effects](https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert)
- [OpenAI-compatible chat request shape](https://developers.openai.com/api/reference/resources/chat)
- [Windows generic credential storage](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew)

## Acceptance evidence and limits

`scripts/long_audio_benchmark.py` creates real 1/3/10-hour files with bounded
memory, exact frame counts, checkpoint reopen, cancellation and checksums. It
explicitly repeats a short procedural score; this is streaming validation, not
full-length original neural composition or music-continuity acceptance.

`.github/workflows/carr-audio.yml` runs the exact revision on Windows, with a
SHA256-pinned CI-only FFmpeg wheel, native SAPI, wx controls and Credential
Manager. `scripts/windows_audio_smoke.py` keeps manual NVDA, physical keyboard,
device playback, native-speaker assessment and neural inference separate from
automated success. CI does not call commercial APIs or publish generated audio.

Full V3 acceptance still requires the remaining specification: complete
Balabolka workflow parity, all optional formats, multilingual OCR model manager,
language-specific prosody quality, microphone/device controls, full effects and
player parity, CSL/Word/synchronization, large-library scale benchmarks, general
local LLM tool planning, real optional models and independent manual Windows/NVDA
acceptance. This implemented audio slice is not a claim that all V3 gates are done.

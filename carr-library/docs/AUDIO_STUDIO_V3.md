# Local reading and audio studio

This implementation follows `UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md`. It extends the
existing desktop and command-line entrypoint. Library quotations remain bound
to their original source; narration edits are a separate versioned derivative.
The previous sealed application package is not replaced by this source change.

## Desktop workflow

Open **Audio > Audio Studio** or open the selected book as a narration copy.
The Studio uses named native controls and three pages: Script, Preparation and
Production. Enter text, select an installed local voice, select an output folder,
preview the production plan, then choose **Render / resume**. Work runs outside
the UI thread; Cancel preserves accepted checkpoints. Status and errors are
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

**Back up audio project** includes the saved project, recoverable drafts, assets,
cache, generated audio, MIDI and manifests in a checksummed ZIP64 snapshot.
**Restore audio snapshot** verifies a snapshot into a fresh folder and rebinds
the output location. Stop a running render before backing it up. This snapshot
is separate from the research-library backup and from installed model/voice
assets. API keys, executable runtimes and unrelated private files are excluded.

## Explicit script directions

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
# Second chapter
Narrator: This chapter has no background music.
```

Replace voice IDs with the IDs shown in the voice list. Distinct roles can use
different installed voices. `[sound door.wav gain=0.5 pan=right]` uses an
explicitly supplied PCM WAV in the project's `assets` folder. A sound asset's
hash participates in the render identity. Unsupported voice-language or
pitch/rate controls fail instead of silently substituting a different engine.

Production writes a PCM WAV master, chapter WAV files, separate role/music/effect
stems, SRT with measured line boundaries, chapter metadata, timeline JSON,
checksums and measured peak/loudness. Word timing is not inferred. Compressed
exports depend on codecs in the explicitly installed FFmpeg build. DSP uses
typed numeric presets for EQ, filters, gate, dynamics, denoise, delay and music
ducking. A numerical level measurement does not establish listening quality.

## Graphic equalizer

In **Role and master effect chains**, add **graphic_equalizer** to the chosen
role or master. Its ten named numeric controls set gain for 31.5, 63, 125, 250,
500, 1000, 2000, 4000, 8000 and 16000 Hz. Each accepts -24 to +24 dB; zero leaves
that band inactive. The controls use fixed octave bands through the same local
equalizer processing as the existing parametric effect.

A nonzero band must be below half the selected processing sample rate. For
example, a 16000 Hz band cannot be enabled in a 24000 Hz project. An unsupported
nonzero value is refused even in a retained bypassed step; setting that band to
zero preserves the rest of the chain without resampling or substituting a
different effect.

Graphic EQ uses the existing chain order, bypass, presets, Apply and Cancel.
Role processing changes only that role's derived audio; master processing
retains the measured programme timeline and existing chapter boundaries.
Original text and source audio stay unchanged. Use the existing measurements
and listening checks to assess the result; selecting numeric gains is not
evidence of perceptual quality.

## Local engines and large jobs

SAPI 5 uses installed Windows voices. The backend also supports reviewed local
Piper and dordiai-voices manifests and eSpeak when installed. On builds containing
FFmpeg's Flite filter, five basic English voices are discoverable. These are not
proof of natural Ukrainian or Slovak speech. Legacy SAPI 4 and ACE-Step remain
explicitly unavailable until their compatibility adapters are validated.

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


## Explicit long-silence review of completed audio

In **Audio > Audio Studio > Production**, choose **Inspect long silence** after
the current plan has a completed render. The native criteria dialog starts with
**Sample threshold (dBFS, -192 to 0)** at **-50** and **Minimum interval duration
(seconds; greater than 0, up to one year)** at **2**. The threshold is inclusive:
a frame qualifies only when the absolute PCM16 sample in every channel is at or
below that threshold. A strictly negative threshold excludes the full-scale
negative sample; exactly 0 dBFS includes the entire representable sample range.
This is a sample measurement, not a perceptual or speech-activity classifier.

The minimum duration is rounded upward to whole frames using the submitted
number's shortest decimal representation. Findings have exact half-open frame
ranges, alongside start, end and duration in seconds. The readable result also
shows the sample rate, total frames, original WAV hash, PCM hash and completed
production identity. At most 4,096 intervals are retained in the report. The
total count and omitted count remain explicit; a full list never implies that
there were no further matches.

An overlap with an explicit structured-script pause is shown as timing context.
It does not classify the pause as correct, excuse a finding or prove an
unplanned defect. Music or clips can overlap a scripted pause, and natural or
deliberate quiet may occur elsewhere. Use listening and the original source to
review the findings. No automatic failure, trimming, signal rewriting, ASR or
quality PASS follows from this inspection. A result with no matching interval
means only that no interval met the selected criteria.

Inspection uses the current Studio worker and shared local resource policy.
**Cancel studio operation** cancels the review. The completed render, original
script, cache, journal and existing measurement values are retained unchanged.
A project/library change or a destroyed window revokes the current request;
an obsolete completion does not replace the new owner's result or error text.
Opening the dialog or inspecting audio never starts playback or synthesis.

After inspection, **Save silence review report** lets you choose a new JSON
file outside the private library and source audio project. Saving rechecks the
same completed artifact graph, current source, selected criteria and displayed
review identity, then uses the existing create-only export writer. An existing
file is not overwritten. The report retains exact source/plan/receipt and WAV
identities without creating another project-state or backup namespace. A saved
report describes the measured source at that time; it does not change later
audio or become an independent source authority. Cancellation before publication
leaves no completed report. If publication committed and later cleanup reports
a problem, retain the saved file and its receipt instead of repeating the export.

The focused portable suites are tests/audio/test_silence_review.py and
tests/ui/test_silence_review.py. The native scripts/windows_studio_silence_smoke.py
exercises the actual Studio controls and worker over a real completed synthetic
PCM artifact, including exact frames, resource cancellation, direct native
destruction and the same report writer. The destination answer is controlled
for that automated probe. These additions are source-reviewed until their own
exact-head execution is recorded; manual NVDA, physical playback and listening
quality remain separate acceptance.


## Explicit music directions, scene effects and channel routing

Open **Role and master effect chains** from the existing production controls.
The target list includes individual roles, scenes and the master. Edits remain
a draft until **Apply**; **Cancel** preserves the prior plan. Closing a nested
dialog or its owner revokes that dialog's choices.

For a scene, **Scene mix and music directions…** can retain current music,
remove it, or enable explicit directions. Available genre presets are ambient,
cinematic, classical and electronic. Instrument families are piano, strings,
organ, brass, woodwind, mallet and synth. Choose a key, major/minor mode and
3/4, 4/4 or 6/8 meter. Intensity is from zero to one; fade-in and fade-out are
seconds, each bounded to 60. The cue also retains its explicit tempo and gain.

These are typed choices for the existing selected engine and reviewed profile.
Procedural audio remains a tone preview; the corresponding instrument choices
are represented in MIDI. A FluidSynth SoundFont or a neural model can sound
different. The adapter does not download a runtime, silently replace an engine
or establish an acoustic-quality verdict.

A selected scene can use the existing effect types and an explicit wet/dry
mix. Scene processing applies to the completed scene mix and keeps its exact
frame extent. It does not move the source speech or chapter timeline.
Independent role, music and sound-effect stems are retained before scene
processing and final mastering, so they remain separately usable.

For a role, **Role routing and stem channels…** offers normal stereo placement,
left-only or right-only output, plus a one- or two-channel independent role stem.
Explicit left/right routing requires centered pan. After role effects, the
processed channels are averaged before placement into the chosen output
channel; this is distinct from ordinary stereo panning. Mono stems are an
explicit export choice, not an implicit loss of the master channel layout.

Only an active new direction, scene processing choice or route/stem choice
uses production-plan version four. Versions one through three retain their
previous saved forms and existing cache identities. The current source,
selected model/profile, effect and route choices participate in the relevant
render identity. Changing music or scene processing does not invalidate
unchanged raw speech unnecessarily. Completed chunks retain the existing
cancellation, verification and resume behavior.

Actual PCM routing, fixed-frame scene processing, MIDI directions, fades and
cache reuse have dedicated contracts in the existing audio tests and native
Studio/effect probes. Read their exact-head receipts for executed status;
model inference, extended-duration neural continuity, physical listening and
manual NVDA remain separate acceptance.

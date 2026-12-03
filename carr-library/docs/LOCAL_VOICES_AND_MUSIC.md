# Local voices and music

This implementation adds working local adapters and a resumable local score
generator to the same application. During synthesis or generation, these adapters
do not download models, install voices, send source text to a service, or silently
select another engine. The setup actions described below can download reviewed
components after explicit user authorization.

## Installed voices

`audio.engines.default_registry()` discovers Windows SAPI 5 voices through
System.Speech, the separate 32-bit SAPI 5 view when available, installed eSpeak
NG, and the Flite voices included in a selected FFmpeg build. `voices()` returns
usable profile records; `capabilities()` also explains missing engines.

The shared synthesis boundary is:

```python
registry.synthesize(
    text, destination_wav, voice="sapi5:default", language="en",
    rate=0, pitch=0, volume=1, cancelled=is_cancelled,
)
```

Text is data. SAPI receives a fixed encoded PowerShell program and JSON on stdin;
it calls `Speak(string)`, not `SpeakSsml`. Flite reads a fixed local text filename;
the script never becomes a filtergraph or a shell argument. eSpeak and Piper
receive text on stdin. All outputs are verified PCM16 files, staged beside the
destination and published without replacing an existing file. Cancellation
terminates the owned worker process tree. Individual speech requests have
bounded text, PCM, diagnostics and time budgets; the production scheduler splits
long scripts into requests instead of limiting an entire book.

SAPI exposes integer rate and volume. eSpeak exposes rate, pitch and volume.
Piper exposes length scale and volume. Basic Flite voices expose volume and
English speech; they explicitly reject another language or unsupported native
prosody. The studio's separate audio effects can change rendered audio, which
does not constitute native pronunciation or expressive speech synthesis.

Legacy SAPI 4 has an explicit local setup route: **Tools → Local engine profiles →
Review installed SAPI 4…**. Select the installed voice folder, acknowledge permission
for direct synthesis and WAV export, choose an exact voice and language, then enter
a short test text in that language. An optional license document is bound to the
bytes reviewed by the owner. Registration requires an initial non-silent PCM16
probe followed by a fresh render while the selected voice and observed runtime
files remain held against replacement. SAPI 4 does not become available through
automatic discovery or a fallback to SAPI 5.

The fixed worker runs in the installed 32-bit Windows PowerShell host. It pins the
selected ModeID, both effective COM runtime registrations, voice files and loaded
runtime modules; changes require a new local review. No legacy voice or runtime
installer is bundled. Actual x86 ABI checks and source contracts have their own
recorded acceptance; they do not qualify an untested third-party voice. See the
[owner setup guide and compatibility limits](SAPI4_COMPATIBILITY_UK.md).
Native SAPI 5 has a Windows-only real-speech regression. Linux tests of its fixed
command/data boundary are not Windows speech or NVDA acceptance.

Piper manifests use the standalone executable interface by default. For the
Python Piper CLI, set `settings.cli` to `python-module` and list the reviewed
interpreter, runtime, Piper module and its local dependencies in the same
inventory. The adapter calls the fixed `piper` module with a local model and
configuration and writes a PCM file through the existing speech worker.
The Python Piper runtime and individual model assets have independent license
and distribution requirements. [Python Piper](https://github.com/OHF-Voice/piper1-gpl)

For Ukrainian with the Python Piper interface, put a combining acute accent
directly after the intended vowel in the performance copy. For an eSpeak
model (including older configurations with no phoneme_type), the worker moves
the stress marker in the eSpeak phoneme sequence before synthesis. A text
model with a declared combining acute token receives the original marked
Ukrainian spelling instead of IPA. A missing stress token, unsupported front
end or ambiguous marked vowel fails preparation rather than silently dropping
the mark. These are input contracts, not acoustic stress qualification.
Standalone eSpeak Piper has no qualified explicit-stress transformation: the
engine rejects marked Ukrainian words before launching that process, and offers
the reviewed Python-module route. A text model with the declared stress token
remains admissible with either interface. Invalid or unsupported marked input
fails before a child process or a WAV publication. The standalone Ukrainian
cache adapter revision is advanced so earlier unqualified stress output is not
reused. The project retains the source spelling separately from the performance
copy.

Example upstream configurations: [Ukrainian TTS medium (text, acute token
45)](https://huggingface.co/rhasspy/piper-voices/blob/0f820d155f56c1eff931a0089e248431b2194181/uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium.onnx.json)
and [Lada x-low (legacy eSpeak)](https://huggingface.co/rhasspy/piper-voices/blob/3475057b92be4689f5c41951c4eb91570a5f8268/uk/uk_UA/lada/x_low/uk_UA-lada-x_low.onnx.json).
Neither configuration review nor a synthetic subprocess test establishes
real ONNX inference, listening quality, or redistribution clearance.

## dordiai-voices

The adapter is named **dordiai-voices** and uses an independently written client
for its observed JSON-lines worker interface. No source, private voice catalogue,
reference recording, model or add-on binary is copied into this repository.

The separately installed runtime supplies `nvda_worker.py`, its embedded Python,
models and `models/voices/catalog.json`. A versioned local installation manifest
must declare `protocol: nvda-worker-jsonl-pcm24k-v1`. Voice names and languages are
read from the installed JSON catalogue; there is no fixed voice count.

One reference request identifies the chosen profile, language, original text and
numeric controls. The worker returns bounded JSON lines containing base64
`chunk` or `pcm` data, at 24 kHz mono PCM16. The client requests `next` between
chunks, handles loading status, checks alignment and total bytes, rejects mixed
completion/data messages, and streams PCM straight to disk. A bounded writer
thread keeps cancellation responsive even when a model worker stops reading a
large Unicode request. Cancel/drop requests are followed by terminating the
owned process when necessary; partial audio is not published.

The wrapper denies Python network and child-process audit events and removes
host credential variables from the worker environment. Native English and
Russian responses must identify both the selected profile and the native
renderer on every PCM response. Missing renderer fields and baseline fallback
audio are refused before publication. Earlier Dordiai cache identities are
invalidated; unrelated speech adapters retain their existing identities.

An installation reviewer can explicitly admit one native Russian child using
this optional settings object. These example paths are synthetic slots, not an
owner installation layout:

```json
{
  "native_russian_process": {
    "protocol": "pockettts-serve-pipe/1",
    "executable": "runtime/models/native-demo/voice-child.exe",
    "config": "runtime/models/native-demo/settings.json",
    "profiles": "runtime/models/voices/fixture-profiles"
  }
}
```

Every file remains covered by the complete reviewed manifest. The executable
and configuration must share a directory beneath this worker's models; the
profile directory must be covered by the same manifest beneath its references.
The fixed argument vector is executable, `serve-pipe --config`, selected config,
`--profiles`, selected profile directory. Only that cwd, explicit pipes, a
snapshot of the sanitized environment and the observed non-breakaway Windows
flags are admitted. The executable/configuration hashes are rechecked at the
actual launch. Shells, alternate arguments, environment overrides, additional
children, session escape and other process APIs remain denied. Without this
setting the Russian child route is not advertised. Selecting another native
profile directory requires its own explicit reviewed manifest.

The application's existing Windows Job or POSIX process group owns the entire
worker family, including the admitted child. Cancellation, timeout, completion
and failure still wait for family cleanup before releasing the operation.
These Python hooks are a calling-protocol restriction, not an OS sandbox:
reviewed native code can perform file or network syscalls. The separately
installed interpreter, native dependencies and model resources remain trusted
software. Synthetic process tests establish neither private neural inference,
Windows voice quality, listening acceptance nor redistribution clearance.

## Model installation manifests

`LocalModelManifest` reads only an explicitly selected local JSON file. Schema 1
records the engine, model identity, exact 40/64-character revision, license,
acceptance flags, relative asset paths with SHA256 values, and engine settings.
Remote URLs, traversal, alternate streams, symlinks/reparse points, duplicate JSON
fields, nonfinite values, moving revisions and changed assets fail closed.
Verification streams file bytes and supports cancellation and a configurable
asset-byte budget.

Piper requires manifest-listed ONNX/configuration files. dordiai-voices and
MusicGen also require a complete inventory of regular files under the local
installation directory; unlisted files or linked subdirectories are rejected.
Voice cache identities reverify pinned assets, so modification or revoked
manifest acceptance cannot be hidden by an already rendered audio cache.

Acceptance flags record an explicit installation decision. A hash establishes
identity; it is not a security review, a license grant or a voice-consent grant.
Nothing in this module downloads or prepares an unreviewed model automatically.

## Working procedural music

`render_music(...)` returns the generated WAV, MIDI, source manifest and exact
frame count. `generate_music(...)` returns the WAV path for production jobs.
Parameters include duration, mood, tempo, seed, source gain, sample rate,
cancellation, progress and an explicit disk budget. Supported moods are calm,
suspense, bright, sad, neutral, energetic and dark. Sample rates are 8000, 16000,
22050, 24000, 44100, 48000 and 96000 Hz.

The procedural composer produces original note events with repeatable seeded
decisions, chord progressions and melody variations. FFmpeg supplies sine
synthesis, envelopes, mixing and PCM encoding; this is a basic synthesized
instrumental score, not neural music, a recording, sampled orchestral instruments
or a claim of professional composition quality. Motifs and chord patterns recur;
recorded audio is not looped. A standard MIDI file preserves the note events for
later use in a compatible tool. An optional verified FluidSynth/SoundFont renderer now reuses that exact MIDI.
See [local music adapters](LOCAL_MUSIC_ADAPTERS.md) for its installation contract
and actual short native-library evidence.

Four-bar chunks are independently rendered and hash-checked. A stable JSON
journal is saved after every accepted chunk. Cancellation preserves completed
chunks; restart verifies and reuses them, while a corrupted chunk is regenerated.
A file lock protects one output from concurrent writers. Changed score settings
require a new destination. The final concat uses internal numeric filenames and
file-only protocols, streams from disk, and enables RF64 for WAV data beyond the
ordinary RIFF size limit. Matching companion MIDI/provenance files from an
interrupted publication can be recovered without overwriting different files.
There is no ten-minute ceiling: disk budgets and engine chunk sizes are separate
from total project duration.

## Optional MusicGen

MusicGen is a selectable optional local engine for the personal noncommercial
profile. The Windows setup command **Set up MusicGen... / Налаштувати MusicGen...**
in Tools uses the official **Transformers 4.33.3** backend. The same setup is
available through `SetupLocalMusicGen.cmd`; the six-step user route is in
[START_V3_UK.txt](START_V3_UK.txt). Set up FFmpeg first, then explicitly accept
the model terms and review the new component folder; at least 8 GiB must be free.

The setup prepares its own CPython 3.11.18 CPU environment, pinned wheels and
`facebook/musicgen-small` at revision
`4c8334b02c6ec4e8664a91979669a501ec497792`. The explicit
`settings.backend = "transformers"` profile binds the reviewed Transformers
source `bffac926ca6bc6c965a92bfbfd00c567a2c0fb90`, exact implementation hash,
`model.safetensors` and all eight model sidecars. The model weights use
CC-BY-NC-4.0; the setup requires personal noncommercial acceptance and checks
its Windows qualification before ordinary installation. It downloads only
during this explicit setup. The resulting named profile is saved in the
selected library when setup is launched from the application's menu.

Older registered AudioCraft profiles use the separate local-directory
`MusicGen.get_pretrained`, `generate`, and `generate_continuation` interfaces at
source revision `896ec7c47f5e5d1e5aa1e4b260c4405328bf009d`. Those profiles require
their own reviewed `state_dict.bin`, `compression_state_dict.bin`, compatible
Python/runtime, offline text-encoder cache and trusted-checkpoint acceptance.
Their manifests do not become Transformers profiles automatically.

Both paths require the full hash-pinned local inventory and exact selected
device and executable. The fixed workers enable offline framework modes,
strip host credentials and deny Python socket/network and subprocess audit
events before loading a model. Missing dependencies fail; there is no remote
download fallback during generation. The Transformers setup warms its own
cache before sealing it, and the worker uses that same owned cache.

Generation uses bounded 25-second chunks with up to five seconds of preceding
audio as continuation context. Each cached chunk records its parent checksum, so
a changed preceding chunk invalidates dependent continuations. PCM normalization
and resampling are delegated to FFmpeg. A full multi-hour waveform is never
passed to MusicGen or loaded in RAM. Model loading occurs per uncached chunk in
this adapter; throughput, GPU compatibility and continuity require measurement
on the chosen installation. Five seconds of continuation does not guarantee
musical coherence over hours.

The exact source and native Windows results are tracked separately in
[WORK_STATUS_UK.md](WORK_STATUS_UK.md). Source tests alone do not establish
successful model inference, listening quality or long-form continuity; the
Windows setup's qualification state is bound to the selected pinned runtime.
An AudioCraft result does not qualify the Transformers runtime or vice versa.
ACE-Step has an optional adapter for the pinned 1.5 interface, with reviewed
local manifests and auto-download/code-sync disabled. Its synthetic worker
contract tests do not establish model inference; see
[local music adapters](LOCAL_MUSIC_ADAPTERS.md).

## Reproducible evidence

The focused tests run with:

```text
python -m pytest -q tests/audio/test_model_manifest.py tests/audio/test_engines.py tests/audio/test_music.py
```

The actual Linux validation used FFmpeg 7.1.5, which enumerated local Flite awb,
kal, kal16, rms and slt voices. A real English speech sentence produced nonzero
24 kHz mono PCM16. Actual procedural checks cover deterministic waveform/MIDI,
seed changes, exact sample counts, source gain/headroom, a 601.125-second score,
cancel/restart, checksum corruption repair, no overwrite and recovery of matching
publication companions. A sparse RF64 fixture tests large-file metadata only;
it is explicitly not many-hour audio generation or neural evidence. SAPI actual
speech runs only on Windows. Listening quality, physical audio devices,
Ukrainian/Slovak neural pronunciation and NVDA acceptance remain separate gates.

## Primary interface references

- [Microsoft SpeechSynthesizer](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer?view=netframework-4.8.1)
- [Microsoft speech rate](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer.rate?view=netframework-4.8.1)
- [FFmpeg audio filter documentation](https://ffmpeg.org/ffmpeg-filters.html)
- [eSpeak command-line interface](https://espeak.sourceforge.net/commands.html)
- [Piper official CLI source](https://github.com/OHF-Voice/piper1-gpl/blob/main/src/piper/__main__.py)
- [Pinned Transformers MusicGen implementation](https://github.com/huggingface/transformers/blob/bffac926ca6bc6c965a92bfbfd00c567a2c0fb90/src/transformers/models/musicgen/modeling_musicgen.py)
- [Pinned MusicGen Small model and terms](https://huggingface.co/facebook/musicgen-small/tree/4c8334b02c6ec4e8664a91979669a501ec497792)
- [Pinned AudioCraft MusicGen interface](https://github.com/facebookresearch/audiocraft/blob/896ec7c47f5e5d1e5aa1e4b260c4405328bf009d/audiocraft/models/musicgen.py)
- [Pinned AudioCraft local model loading](https://github.com/facebookresearch/audiocraft/blob/896ec7c47f5e5d1e5aa1e4b260c4405328bf009d/audiocraft/models/loaders.py)
- [Pinned AudioCraft weight license](https://github.com/facebookresearch/audiocraft/blob/896ec7c47f5e5d1e5aa1e4b260c4405328bf009d/LICENSE_weights)

### Explicit local Piper multi-speaker profiles

For an already reviewed multi-speaker ONNX/config pair, set manifest
`settings.speaker_ids` to an ordered array of distinct numeric IDs, e.g.
`[0, 1, 2]`. The existing registry enumerates each selected voice separately,
using the hash-pinned configuration's speaker names where available, and binds
the chosen numeric ID to both the local CLI's `--speaker` flag and cache identity.
The reviewed Ukrainian TTS medium configuration at revision
`0f820d155f56c1eff931a0089e248431b2194181` maps 0 to lada, 1 to mykyta,
and 2 to tetiana. Existing manifests without this optional field retain their
original single-voice identifier and command. Enabling the field changes the
manifest identity; explicitly reselect the desired voice in saved reading or
narration settings. Invalid IDs/configuration are rejected, with no silent
speaker substitution. Actual acoustic separation, model license and installed
runtime qualification remain separate from this source contract.

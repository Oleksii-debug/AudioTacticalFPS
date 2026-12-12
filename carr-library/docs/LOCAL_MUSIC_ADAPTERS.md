# Optional local instrumental engines

The existing Audio Studio renderer accepts four explicit music engines:
procedural, MusicGen, FluidSynth and ACE-Step. Every installed engine uses the
same scene cue, chunk checkpoint, cancellation, MIDI/provenance publication and
project cache contracts. A missing installation raises a clear error. There is
no model, SoundFont or runtime download and no provider fallback.

## Receiver acceptance snapshot — 2026-12-09

The historical qualification sections below are preserved with their own dates
and exact revisions; their earlier NOT_RUN statements are not current status.

- The existing optional ACE-Step right-outpainting profile has actual bounded
  Windows 20-second/two-window and Linux 120-second/twelve-window evidence
  with verified retained parents, cancellation and resumption. See
  [PR #3457](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3457),
  [Windows run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48163791230),
  [Linux run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48163791364).
  This does not establish a multi-hour original composition or subjective
  continuity; the final join RMS measurements were roughly 42–46 dB below
  the overall RMS, and repeated inference was not bit-identical.
- The receiver [#3307](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3307)
  includes the music source graft [#3505](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3505)
  and the qualification entrypoints and rights record
  [#3570](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3570).
  Their source results do not constitute fresh whole-receiver model execution.
- Read the [exact dependency lock and rights audit](acceptance/RES05_ACESTEP_LOCK_RIGHTS_20261208.md)
  before preparing a local profile. The reviewed ACE-Step profile is test-only;
  MusicGen noncommercial weights remain restricted. FluidSynth runtime,
  SoundFont, model components, dependencies and generated output must be
  reviewed separately. No automatic download, paid provider or release
  permission is implied.
- D05-A is scoped DONE. D05-B is independently accepted for the exact
  three-scene real-execution scope (see the 2026-12-10 update below); D05-C
  remains BLOCKED. Professional listening, physical keyboard/NVDA, exact
  distribution clearance and common-candidate acceptance remain unaccepted.
  No final build or installation is authorized by this guide.

## Current real-execution acceptance update — 2026-12-10

The current release-control record accepts D05-A and D05-B, not all of
Direction 5 or Plan 3. The following results belong to distinct exact scopes.

- **Real extended neural composition, D05-B DONE:** [PR #3777](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3777),
  exact source `a0fd44c2b729c9ca0d0bd5d48b9187bc5001438f`,
  [run 48422305948 / job 148726560729](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48422305948/job/148726560729).
  Actual local ACE-Step Turbo produced three distinct 40-second scenes,
  12 original 10-second windows and nine within-scene continuation links.
  Stop/reopen at two and six accepted windows, then completion and completed
  reopen, required 2/4/6/0 new model calls respectively. Accepted prefixes
  remained unchanged. The resulting 120-second master is 48 kHz stereo
  PCM16, -25.68 LUFS and -11.03 dBTP; measured controller elapsed time
  3593.42 s and child peak RSS 14741016 KiB. Nine within-scene cue joins and eleven
  master boundaries were measured. The independently reviewed original
  19-member evidence ZIP matches SHA-256
  `fa724e76a1a64b232759d54b2ba7ab644746092371adad540f04023c5fcf90c8`.
  [Independent acceptance and scope limits](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/resonance/release-control-v1/carr-library/docs/release-control/evidence/res05-multiscene-20261209/terminal/root-acceptance.json).
- **Representative-generated long streaming, separately accepted:**
  [PR #3774](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3774),
  tested `6ffac2c91b431bc40232cf30e14f093275a915f0`,
  received `16da88b6d28ac3f0311169585aa1249402ca6b4f`. An actual generated
  20-second source was repeated into 1/3/10-hour streaming outputs; the
  five-hour partial Stop cleanup and separate-process regeneration from
  durable cache were verified. This is **not** 1/3/10 hours of original
  neural composition. Full-length original neural hours remain unverified.
- **Rights:** the tested ACE-Step installation is a reviewed test-only
  profile. Model-card claims and weight identity do not establish final
  redistribution or generated-output clearance. MusicGen's noncommercial
  weight terms and the independent SoundFont/runtime obligations still apply.
  No automatic downloads, paid/cloud generation or rights-profile expansion.
- **Remaining:** independent listening and musical suitability, physical
  keyboard/NVDA/device acceptance, exact rights and material-dependency
  compatibility on the elected common candidate. No new model execution,
  installed-product acceptance or final package is asserted by this update.

## Current acceptance boundary (2026-12-07)

The initial Linux snapshot below is historical; its NOT_RUN statements must not
be interpreted as a present absence of Windows or neural evidence. Each actual
execution remains bound to its own tested commit.

- Windows ACE-Step 1.5 Turbo: [run 47818340693 / job 146626126343](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47818340693/job/146626126343),
  exact source `7130581ee0252f9a3cd7d29d30daa56fd0fe2dd8`. The original
  archive SHA-256 `fa8656fe28bb2c02f84f54e73eeb7db5697d6531cb5b47648b03cc7a3d28f53d`
  passed ZIP CRC; its acceptance/preflight receipts agree on the tested SHA,
  checkpoint revision `19671f406d603126926c1b7e2adc169acbcade22`,
  pinned source `ca1e85fe9430179831e6bc6be790c332190a3866` and manifest
  SHA-256 `2311498929c47bb59d3359d0c1bb1719f31e481b76031adbd22956f4aa1cf208`
  (37,305 files, 7,552,632,810 bytes). Actual CPU float32 transport;
  528,000 mono PCM16 frames at 48 kHz (11 s), -35.75 LUFS, -16.55 dBTP,
  zero rail samples, 1054.938 s, sampled process-tree peak 13,458,386,944
  bytes; Stop, verified resume and scoped outbound TCP refusal passed.
  This is not a long single-call Windows run or a general OS network sandbox.
- Windows native FluidSynth: [run 47818282979 / job 146625928235](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47818282979/job/146625928235),
  same exact source. ZIP SHA-256
  `33f1a91c6e162a74e494960146c2db79a9bc8976f4364981b12e7a1ce9d5ec16`,
  CRC PASS; native XML 32 PASS and Unicode XML 1 PASS, no failures or skips.
  Actual 180.125-second, 26-chunk library render: 1,441,000 frames at 8 kHz,
  8.342 s, -45.61 LUFS, -31.95 dBTP, unclipped. Child RSS was not measured.
  Native DLL SHA-256 `4a7b99879f5166d792f02060b8d9b4d4912ada2042c3698b99a9597ac8c53fb2`;
  TimGM6mb.sf2 SHA-256 `c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854`.
  Archived runtime notice is LGPL 2.1; the SoundFont's Debian notice is GPL-2
  (version 2). The native fixture also has separate SDL3 and sndfile DLLs.
  This is a verified test asset, not permission to bundle all dependencies.
- On receiver `ca64ae40724a0c7aa55ac77056864831ee129705`, all seven blob
  identities for audio `music.py`, `engines.py`, `ffmpeg.py`,
  `model_manifest.py`, `music_binary.py`, `production.py` and
  `test_res05_native_fluidsynth_profile.py` match the exact tested source.
  This establishes selected source identity only, not a fresh run or
  whole-tree acceptance. The exact post-Float32 MusicGen and actual
  61-second ACE-Step Linux evidence is recorded in later sections.
- Listening, physical NVDA speech, musical continuity, actual multi-hour
  neural synthesis, final installed product and complete distribution
  rights remain separate acceptance gates. MusicGen weights remain
  CC-BY-NC-4.0, and the ACE-Step preflight declares test-only rights review;
  neither runtime qualification establishes unrestricted distribution.

## Neural seed and repeatability contract

The public cue accepts a nonnegative 63-bit seed. Both pinned neural workers
receive `(seed + chunk_index) mod 2**31` (the existing outer 63-bit wrap does
not change this result). Seeds separated by 2**31 therefore alias at the
worker boundary; different requested seeds do not guarantee distinct audio.
The original requested seed remains in the recipe and cache identity, and
retained chunk identities are not changed. The mapping is not evidence of
bit-identical output across hardware, runtimes or independent inference.
The manual neural seed label distinguishes this from procedural composition.

DONE — manual engine chooser labels (PR [#3147](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3147),
source `e6f72e8e67f1882c913e33a52a418e501b2199ee`,
[run 47922092814](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47922092814)):
Linux 1230 + 1092 + 18, Windows 1229 + 1073 + 18, native FluidSynth 41,
physical ENOSPC 3 = 4704 passing test executions, 39 skipped, zero failures.
Integrated as `f74c5d7ee8839070280795324429f0208bdd2ec1`. This is source
chooser acceptance plus existing native regressions, not NVDA speech or new
neural inference.


## Source acceptance — seed mapping and subsecond true peak (2026-12-07)

DONE — seed mapping and localized settings, exact candidate `4686425f27b3757ebae1ca1af51bfb005ce577cd`, [PR #3156](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3156), [run 47932470992](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47932470992): Linux 1240 + 1098 + 18, Windows 1239 + 1079 + 18, native FluidSynth 41 and physical ENOSPC 3 = 4736 passing executions, 39 skipped, zero failures.

DONE — subsecond PCM analysis-only zero-padding fallback, exact candidate `7ac3002b7f424199e169281b4ecb053a459a15ca`, [PR #3158](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3158), [run 47933008608](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47933008608): Linux 1230 + 1104 + 18, Windows 1229 + 1085 + 18, native FluidSynth 41 and physical ENOSPC 3 = 4728 passing executions, 39 skipped, zero failures. Original PCM, duration and LUFS are preserved. This fixes analysis, not final mix gain or mastering. The two suite totals overlap and must not be added as unique tests. Combined tree acceptance, new inference, physical NVDA and listening remain NOT_RUN at integration candidate creation.

DONE — the combined candidate `35e439c4da69b84ac0538879f94362e49da9b9a9`, [PR #3173](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3173), [run 47944142519](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47944142519), completed 2368 Linux + 2348 Windows + 41 native FluidSynth + 3 physical ENOSPC = 4760 PASS, 0 FAIL, 39 SKIP. Merged as `e6fcfe760c4127fec0b2eff088b330e5b75748e8`; the seven code/test blobs and workflow blob exactly match the qualified candidate. Whole merged-tree rerun remains separate. Extended independent Linux FFmpeg 7.1.5 component probe on the exact measurement body (test doubles for process/lease/parser) covered 8/22.05/32/44.1 kHz, mono and unequal stereo, 1/8/0.1-second frame cases: 24 PASS, 0 FAIL, 16 recovered undefined native peaks; original bytes, LUFS and LRA preserved. Full-package regressions for this extension, new inference, listening, NVDA and rights remain NOT_RUN at candidate creation.

## Initial Linux acceptance snapshot (historical)

The FluidSynth shared-library backend actually rendered a 1.25-second mono
PCM16 recording at 8 kHz, exactly 10,000 frames, on Linux with installed
FluidSynth 2.4.4 and TimGM6mb. FFmpeg performed conversion and the existing
renderer published the MIDI and provenance companions. Recorded WAV SHA256:
616fe147c997d3684810dad8c26099032763472f27c7afeca5f70eebc2137adf.
This was a short functional probe, not a listening or native Windows test.

After recovering the execution environment, the focused adapter, original music,
manifest and production suites passed: **66 tests and 7 subtests**, Python 3.12,
21.47 seconds. Actual FluidSynth coverage rendered a 16.125-second score in
three chunks, preserved its first accepted chunk across cancellation/resume,
measured nonzero unclipped PCM, matched the procedural renderer's MIDI, and
rendered a production scene. Mutating the SoundFont invalidated a completed
project before cached output reuse. These tests used the installed native
library and sound bank, with no download or installation.

FluidSynth CLI/Windows behavior, human listening, instrument release continuity
and every ACE-Step model inference remain **NOT_RUN**. Existing successful
FFmpeg regression evidence belongs to the preceding separate fixes.

No ACE-Step checkpoints or compatible Torch installation were available.
The ACE-Step worker tests use clearly named fake modules to exercise the fixed
protocol, offline checks and returned-file validation. Passing these tests
cannot establish model inference or music quality. Native dependencies are
trusted installation components; the Python audit hook is defense in depth,
not an operating-system sandbox for hostile native code.

## Explicit scene selection

Use structured script mode to interpret music directives:

    [music engine=fluidsynth model_manifest=fluidsynth/manifest.json mood=calm tempo=90 seed=42]
    Narrator: Read these words.

    [music engine=ace-step model_manifest=ace-step/manifest.json mood=suspense tempo=90 seed=42]
    Narrator: The next scene begins.

Manifest paths are relative to the selected production project's models
directory. They never refer to URLs. Literal narration continues to speak
bracketed text as text.

The model manifest remains schema_version 1. Its files object maps every
installed regular file to its actual SHA256, and revision identifies an exact
asset revision or SHA256. license_accepted records the user's explicit review.
Inventories, manifest hashes, paths, licenses and byte budgets are rechecked
before rendering or reusing a completed project. Templates below describe
settings only; they are not valid installed manifests and contain no approved
asset hashes.

## FluidSynth SoundFont profile

The profile engine is fluidsynth and its license describes the selected
SoundFont. settings contains:

| Setting | Meaning |
| --- | --- |
| api_source_revision | 5500b60788287ceb7297f628f75c488d2720f61a |
| backend | cli or library, explicitly selected |
| executable | Manifest-listed FluidSynth CLI path, for cli |
| library | Manifest-listed FluidSynth shared library or DLL path, for library |
| runtime_version | Exact installed 2.x version, checked by the worker |
| runtime_license | Reviewed runtime license and attribution |
| soundfont | Manifest-listed .sf2 or .sf3 asset |
| output_rights_notice | Reviewed SoundFont output conditions and attribution |
| timeout_seconds | Explicit per-chunk worker limit, default 3600 |

The adapter renders the existing deterministic original score. It uses the
same final MIDI as the procedural FFmpeg synthesizer, with four-bar windows
and one preceding bar of instrument release context. Reverb and chorus are
disabled, and FFmpeg trims each result to the planned sample count. The
shared-library worker uses the public sample-clock MIDI/file renderer API;
it never opens an audio or MIDI device. Its interpreter is the running
application's trusted Python with only standard-library imports.

The CLI form is adapted from the existing public PR103 implementation.
Both backends isolate each render in the existing cancellable subprocess
runner and keep accepted chunks for resume. SoundFonts have independent rights:
FluidSynth's LGPL license does not establish the SoundFont's license or output
rights. The local test asset was TimGM6mb, with the installed Debian notice
identifying GPL-2.0-only; that asset is not included in the repository.

Reviewed public API source:
https://github.com/FluidSynth/fluidsynth/tree/5500b60788287ceb7297f628f75c488d2720f61a

## ACE-Step 1.5 profile

The profile engine is ace-step. Set trusted_weights only after reviewing
the exact checkpoints, included Python model code and installed dependencies.
The complete installation must be materialized without links under the
manifest root. The ACE-Step admission uses the shared independent-file check
for the manifest and every inventoried file, including at the production
cache admission, per-chunk verification and final publication boundaries.
Hard-linked copies are refused even when their bytes match; prepare a real
independent copy (not a hard-link cache installation). This is a conservative
filesystem admission contract, not protection against all subsequent native
mutations. settings contains:

| Setting | Meaning |
| --- | --- |
| source_revision | ca1e85fe9430179831e6bc6be790c332190a3866 |
| python | Manifest-listed interpreter executable |
| package_dir | Completely inventoried Python package directory |
| model_name | acestep-v15-turbo, acestep-v15-base or acestep-v15-sft |
| device | cpu or cuda, explicitly selected; no speed promise |
| threads | Integer 1–64, default 2 |
| inference_steps | Integer 1–100; default 8 for turbo or 32 otherwise |
| chunk_seconds | Per-inference duration 10–120 seconds, default 30 |
| timeout_seconds | Per-chunk lifetime 1–86400 seconds, default 3600 |
| output_rights_notice | Reviewed model output rights and attribution |

The installation includes checkpoints/vae, checkpoints/Qwen3-Embedding-0.6B,
and the selected DiT checkpoint. The parent admission checks each
component for a recognized nonempty weights artifact. For every listed index
it reads at most 16 MiB of JSON, checks the index digest against the reviewed
manifest, requires a nonempty weight_map, and checks every distinct referenced
shard is an inventoried nonempty file in the same component directory with
the matching .safetensors or .bin suffix. Duplicate keys, malformed or deeply
nested JSON, path escapes, absent shards and changed index bytes are refused
before durable score workspace creation. This is a conservative structural
profile, not tensor deserialization, verification of tensor completeness, or
evidence of inference. Independent listening and rights review remain open.

The earlier structural preflight (PR #2348, candidate
749266da1d794fb866726a44b67e905b12eadba0) completed the
[exact-source run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47536172924):
Linux 1101 and 838 passed (9 skipped in the second selection);
Windows 1100 and 819 passed (1 and 28 skipped respectively);
real offline FluidSynth 37 passed. These are selection counts, not unique
product capabilities. Integrated as 5e82315f35adc59f62e511e6ba6d70a90aa4a816.
The added shard-index checks require their own exact-head source qualification.
Three critical upstream entrypoints are
checked against fixed reviewed SHA256 values, in addition to the whole profile
inventory. The worker runs Python with -I -S -B, disables executable startup
site hooks, and adds only the declared package directory.

The adapter calls AceStepHandler.initialize_service and
GenerationParams/GenerationConfig/generate_music from the pinned upstream.
Instrumental mode, [Instrumental] lyrics, BPM, key, 4/4 meter, deterministic
seed, disabled LM reasoning and WAV output are explicit. The initializer's
two exact reviewed hooks are restricted to checking local files and rejecting
model-code mismatches. This prevents its normal automatic download/code-sync
paths and does not install an unused language model.

Each result must be one successful local IEEE float32 WAV inside staging.
The pinned upstream GenerationConfig explicitly requests wav32, which writes
SoundFile WAV with subtype FLOAT. The upstream AudioSaver can fall back to
standard wav if that fails; the worker rejects integer fallback and the
parent independently rejects any non-float payload before gain or quantization.
The existing RIFF/RF64 validator admits only finite float32 with validated
geometry at this boundary. PCM16 remains the default published format and
the default at unrelated input boundaries. Raw floats remain intact until
the existing FFmpeg source gain, peak guard and final PCM16 conversion.
Receipts still bind actual sample count/rate/channels. Generated files,
file count, diagnostics and process lifetime are bounded. Source changes
and synthetic transport regression are not proof of actual model inference.

The scene duration has no ten-minute ceiling. ACE-Step operates in bounded
independent chunks with one prompt and successive seeds; seamless neural
continuation, transition quality and native stems are **not accepted** by this
adapter. A final shorter chunk generates the upstream minimum ten seconds and
is trimmed to the exact requested sample count. The provenance describes this
assembly and keeps listening_acceptance as NOT_RUN.

Reviewed primary source, including the public request/result dataclasses and
initializer download behavior:
https://github.com/ACE-Music/ACE-Step-1.5/tree/ca1e85fe9430179831e6bc6be790c332190a3866

Exact-source recheck, 2026-12-03 (product base `5b4fe7ce1ab8bf232148540b7b7d04d582d39305`).
The former `ace-step/ACE-Step-1.5` repository URL redirects to
`ACE-Music/ACE-Step-1.5`. The new repository path was used to fetch the
original bytes at the unchanged pinned commit. Do not change the pin or the
entrypoint digests merely to repair the URL.

| Upstream path | Bytes | SHA-256 |
| --- | ---: | --- |
| acestep/inference.py | 71074 | `f43827def02a1122e2de483961b04f16544e4da9108eed9e42fd529175c15df5` |
| acestep/core/generation/handler/init_service_orchestrator.py | 8568 | `df1e3ac43db9018793adae343760b43c56e7e81648cfcd057730162352c49d72` |
| acestep/core/generation/handler/init_service_downloads.py | 3184 | `02a95f2293dc0cd82ff5046816503668f8339157ba0b18715e061f3142999f8f` |
| LICENSE | 1064 | `05a6bce42a62636d2cfb24139cc008b6b899754e244175814bb5dd2f4a485357` |
| pyproject.toml | 4548 | `b9288eabb1e8eea6334c70b8cd33c9ba07da20c24f7ff5ffb8ff4bb43cd9355b` |

All three code hashes match the product's existing pinned entrypoint map.
The [exact LICENSE](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/LICENSE)
is MIT, copyright 2026 ACEStep; retain the copyright and permission notice.
The [exact pyproject.toml](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/pyproject.toml)
declares version 1.5.0, Python >=3.11,<3.13, Windows torch/torchvision/torchaudio
2.7.1/0.22.1/2.7.1 +cu128 and Linux x86_64 2.10.0/0.25.0/2.10.0 +cu128.
This is upstream metadata, not proof of an installed or functional CPU/CUDA
profile. The code license does not establish checkpoint, VAE, embedding-model,
dependency or generated-output rights. Full manifest inventory, native offline
inference, listening, redistribution and Windows/NVDA remain NOT_RUN here.

Reproduce with a detached checkout of the exact upstream revision and
`sha256sum LICENSE pyproject.toml acestep/inference.py acestep/core/generation/handler/init_service_{orchestrator,downloads}.py`.
On Windows use PowerShell `Get-FileHash -Algorithm SHA256` for the same five
files (preserve original file bytes, not a CRLF-converted checkout). The actual
recheck fetched base64 file bytes via GitHub and computed SHA-256, with a known
SHA-256 test vector, without executing the upstream code.

Public implementation reused for interface integration:
https://github.com/Oleksii-debug/AudioTacticalFPS/commit/9efc5a7f439f63fa2c822771d081eaba0221ccdb

## Mastering a local music scene

The existing studio master effect `loudness` accepts its typed LUFS and
true-peak settings. Master processing revision 3 additionally measures the
private PCM master and may make one constant-gain correction, only when
dry/wet is 100% wet and loudness is the last enabled effect. It does not
normalize otherwise, alter the order of effects, add compression, or change
the measured timeline. The correction is at most 12 dB in either direction.
Admission requires enough project disk budget and free space for a second
private WAV; acceptance requires exact frame/rate/channel geometry, measured
error within 0.1 LU, and predicted and remeasured true peak below the requested
ceiling and existing safety limit with 0.1 dB headroom. These tolerances are
engineering choices, not a normative broadcast certification.

Silence, very short or otherwise unmeasurable material, insufficient peak
headroom, excessive gain or a trial missing the target retain the original
stage. Cancellation, malformed output or an I/O failure abort publication.
The production report's `master_processing.loudness_target` records the actual
measured values and status (`within_target`, `outside_target` or
`unmeasurable`); the status is derived from the final master, including cached
output, rather than a claimed successful gain adjustment. Existing dry/wet
mixing remains linear and does not normalize by default. Revision 3 separates
new master-processing and completed-render cache identities from revision 2.

This does not qualify neural music, musical aesthetics, native Windows
controls, NVDA, encoded-output loudness or distribution rights.

Focused source tests:

    python -m pytest -q tests/audio/test_master_loudness.py tests/audio/test_master_cache_loudness.py tests/audio/test_loudness_silence.py --import-mode=importlib

## Reproduce the focused tests

    python -m pytest -q tests/audio/test_music_adapters.py tests/audio/test_music.py tests/audio/test_model_manifest.py tests/audio/test_production.py --import-mode=importlib

The two actual FluidSynth tests require the installed Linux fixture and skip
explicitly when it is absent. The remaining worker tests exercise synthetic
contract doubles without weights. Native Windows runtime and real ACE-Step
acceptance remain separate gates.

## Verified listening-copy peak correction

After the PCM programme is finalized, the encoded listening-copy guard
measures the actual decoded signal. A lossy copy with a measured true peak
above 0 dBTP is regenerated from the original PCM, never from a previous lossy
copy. The initial candidate is discarded before a new candidate is created.
The total attenuation is limited to 6 dB, with at most three encode attempts.
A retry estimates gain toward -1 dBTP; acceptance requires a measured final
peak at or below 0 dBTP. This is a bounded engineering policy, not a broadcast
standard or a guarantee about every playback device.

FLAC/AIFF preserve PCM, including a possible measured over-full-scale warning.
Unmeasurable peaks are reported as unknown, not as passing. The original PCM
master, chapters, stems and source metadata are not changed. The completed
receipt records initial/final peak, applied attenuation and attempt count,
separately from the PCM loudness target; an attenuated listening copy can be
quieter than that target. The encoded completion key is versioned independently
of reusable speech/music chunks.

Focused source-tree checks:

    python -m pytest -q -s tests/audio/test_res05_peak_guard.py tests/audio/test_res05_encoded_measurement.py tests/audio/test_res05_encoded_production.py

The Linux component qualification used FFmpeg 7.1.5, deterministic stereo
synthetic inputs, actual encoding/decoding and real file operations.
The focused peak-guard replay passed 60 cases against each of the base
encoder and PR426 retained-reader encoder. MP3, M4A, M4B and AAC transient
overruns were corrected; nine encoded formats and silence/short examples
were exercised. Separate 120.125-second MP3 and M4A probes preserved two
chapter boundaries and verified source identity. The full source-tree
production integration, Windows/NVDA, listening, physical devices, model
inference and distribution gates remain NOT_RUN here. Simulated disk-write
failure is not actual disk exhaustion. The final focused Studio message
still needs localized display of the retained correction decision.


## Exact two-window MusicGen CPU recovery (2026-12-05)

**DONE — actual inference, cancellation after the first real chunk, and
continuation from the verified retained PCM parent.** [Run 47542187546,
job 145742732554](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47542187546/job/145742732554), qualification candidate
`cdf8d524821101b73dd252e39c63e766cb3615a1`. The system-isolated Linux CPU
worker rendered 26 seconds / 1,248,000 PCM frames at 48 kHz. First window
25 seconds: 228.329 s wall time; resume: 117.234 s; 1 reused chunk; peak
child RSS 4,100,512 KiB; integrated -41.23 LUFS; true peak -18.21 dBFS.
The second parent SHA-256 exactly matched the first retained chunk
`7c2555d09f3643b1bf8c7a83d50855bfe6a6507f8d358ff9a1d24f05ea33ef33`.
Output SHA-256 `4dfbe1b2058d463ab475fd490fbba224a7bb589b1df4d5462417d419aa955840`.
Manifest SHA-256 `e3d90a90729d8a790f469609906ddfebb0f66d442f9597c6cb9815b00c77b5e9`
(32,888 files, 4,224,285,852 bytes). No assets were uploaded.
This is the minimum two-window recovery qualification, not multi-hour
neural composition, listening, Windows inference, NVDA, ACE-Step inference,
or commercial distribution clearance. MusicGen weights remain CC-BY-NC-4.0.

The original shard-index candidate #2365 (`30c3aec432df31879924fc379de5bf52762c82a3`)
[run 47541900224](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47541900224)
passed Linux 1101 and 857 (9 skipped), plus 37 real offline FluidSynth cases.
Windows donor selection passed 1100 (1 skipped), but recovery had two pytest
setup/teardown errors when the 16 MiB fixture was expanded into a test ID and
exceeded the Windows environment-variable limit. The replacement candidate
uses 16 explicit short IDs, retaining all original payloads and assertions.
Exact replacement Windows execution is pending; the old failure is preserved.


## Exact MusicGen T5 selector qualification (2026-12-05)

DONE: PR #2388, candidate `fc804b0b40d9bbd43df347be310711a547ddd97c`,
[exact source run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47553107144):
Linux 1101 + 859 passed (9 skipped), Windows 1100 + 840 passed (1 + 28 skipped),
real offline FluidSynth 37 passed; all three jobs successful. Integrated as
`cda20280491fdd968251053f810881992fc92f69`. This verifies the selector defense
in depth, not a new MusicGen or ACE-Step inference or installed release.

## Independent-file ACE-Step source qualification (2026-12-05)

DONE: PR [#2406](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2406),
exact candidate `d237093188734cda7156f6d0aa727193c1324778`,
[run 47558776374](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47558776374).
Linux 1101 + 865 passed, 9 skipped; Windows 1100 + 846 passed, 1 + 28
skipped; real offline FluidSynth 37 passed. All three jobs SUCCESS.
Merged as `483a4619e83544ce5937c4b437e16053c40a15fd`.
This accepts the exact source policy and synthetic hard-link regressions,
not real ACE-Step inference, new Windows neural inference, listening,
installation or distribution clearance.

## Production music profile engine binding

The production inventory maps each manifest reference to one reviewed model.
A reference used by multiple scenes must retain the same engine, otherwise
inventory admission fails before rendering; identical-engine references
retain their existing deduplication, and distinct references remain independent.
This prevents the unbrokered path from silently reusing the wrong engine's
model identity. Fifteen synthetic regression cases cover all ordered pairs,
matching-engine reuse, procedural interleaving and distinct references.
Exact integrated source qualification remains pending.

## Selected ACE-Step model-code admission candidate

At upstream `ca1e85fe9430179831e6bc6be790c332190a3866`,
`acestep/model_downloader.py:_check_code_mismatch` returns an empty list
when the authoritative source variant directory is absent. The new
candidate requires the selected Turbo/Base/SFT variant's fixed SHA-256
source and checkpoint copies, plus the shared configuration module,
before the renderer starts the worker. A rehashed matching pair with
different bytes is refused. Hashes were calculated from the exact
upstream GitHub base64 file contents (SHA-256 test vector checked).
This is selected-code structural admission, not a complete audit of
every imported dependency, configuration auto-map, or native inference.
The worker's existing mismatch check is retained. Source qualification,
real inference, listening and Windows/NVDA remain separate gates.


## ACE-Step pre-quantization peak guard

The reviewed 61-second, seven-window Turbo trial (#2779) exposed +0.9 dBTP
and a PCM16 rail at source gain 0.8. The independent single 61-second window
(#2801, run 47696876715) passed at the default gain 0.18: -28.29 LUFS,
-12.23 dBTP and zero PCM rails. These are distinct profiles, not an A/B
comparison of the guard.

The float32 ACE-Step conversion now meters the exact selected, resampled
mono window in the floating domain, after source gain and before PCM16.
It applies a scalar reduction only when the measured input true peak exceeds
-1.2 dBTP. The extra 0.2 dB is an engineering margin, not a broadcast or
programme-wide guarantee. Very short windows are zero-padded for the
measurement only; the published frame count is unchanged. No intermediate
PCM file is stored. The existing diagnostic parser, cancellation and raw
input lease are reused; integer FluidSynth conversion is unchanged.

ACE-Step direct resume settings now bind the float-peak revision. Older
checkpoints are preserved but cannot be credited or mixed with newly guarded
windows. A user must choose a fresh target for an old direct job. Production
scene caching already binds the music module's exact SHA-256.

This is source-window peak protection, not programme normalization: different
overloaded windows may receive different reductions, and concatenation,
mixing, fades, final encoding, and cross-window musical continuity require
their own acceptance. The MusicGen conversion and integer routes are not
changed by this narrow correction.


## MusicGen float peak protection

The MusicGen float worker path uses the same pre-PCM true-peak measurement and
scalar attenuation as ACE-Step, while keeping MusicGen's existing gain-before-
resample filter order and integer PCM route. Direct MusicGen checkpoint admission
binds its own peak-safety revision; older checkpoints remain on disk but cannot
be credited for a new guarded run. Continuation consumes the accepted parent PCM.
An independent FFmpeg 7.1.5 probe on ten synthetic materials reproduced clipping
in the former MusicGen conversion and verified the candidate DSP chain (zero
PCM rails, at most -1 dBTP on non-silent output, quiet inputs unchanged within
2 PCM units). This is not a real MusicGen model run. Native source CI, actual
model replay, musical continuity, final mix headroom, listening and NVDA are
separate gates. The MusicGen noncommercial rights restriction is unchanged.


## ACE-Step explicit float32 transport — follow-up to failed high-gain replay

[Run 47708848838](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47708848838/job/146269549157)
at exact source 3f8cffa2ddc24861f6a00ae5f1e63b1a502d5e16 completed actual
single-call 61-second offline inference but failed the guard acceptance:
2,928,000 frames at 48 kHz, gain 0.8, -15.36 LUFS, +0.09 dBTP, 1,754
PCM rail samples, zero observed input peak measurements, revision 1. The
original artifact 16012248708 (SHA-256
15bc1c6fc35cbe40f92526e8fe5b41032275d2433310af654f20aac9a7281f67)
retains the failure. Raw sample format was not captured in that run.
The former worker used ordinary wav, and the parent bypassed peak metering
for integer PCM. In exact upstream
[AudioSaver](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/audio_utils.py#L284-L309),
wav32 explicitly selects FLOAT while a failed float save may fall back to
ordinary wav. The new strict transport closes that bypass and bumps the
ACE-Step peak revision to 2; revision 1 cannot resume or receive credit.
The replay records raw bytes per sample and requires both observed metering
and actual attenuation at gain 0.8. Corrected real inference **PASS** on the exact candidate
`e4dafca2431cdc13c2108d7fb153145a341d7bea` in
[run 47715593454](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47715593454/job/146290987877):
one actual 61-second window, gain 0.8, `--require-guard`, headroom PASS.
The earlier adverse receipt is not superseded or erased as historical evidence.
The text-evidence archive is [16016126374](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47715593454/artifacts/16016126374)
(SHA-256 from the upload log `7fa0c6ab1386ec33540ffcfcd99a12ac539dac0dbb36108a3f3f61deacfb5eff`;
archive contents were not independently inspected for this receipt).
This is the historical Linux candidate, not a fresh run of the current tree. No listening, final mix,
Windows NVDA or redistribution acceptance is implied.


## Neural assembled-output headroom (accepted source, 2026-12-07)

A true-peak-safe chunk does not imply a true-peak-safe concatenation. A
synthetic FFmpeg 7.1.5 component reproduction of the existing
`_assemble_music_chunks` stream-copy chain at 24, 44.1, 48 and 96 kHz used
two individually safe PCM16 parts (approximately -1.68 dBTP) with an
opposite-phase join. All 12 overloaded join cases measured +0.36 to +0.43
dBTP after concatenation despite zero PCM rails. Uniform gain on the
assembled PCM brought all 12 to -1.2 dBTP without changing frame counts
or the source part hashes. 12 quiet/silent/same-phase controls required
no correction. This is a standalone DSP reproduction, not model
inference or listening acceptance.

The candidate reuses the established true-peak meter after neural
multi-chunk assembly and optional whole-cue fades. Only if the measured
ceiling is exceeded does it stage a second PCM16/RF64 WAV, applying one
constant reduction across the entire cue. It verifies the resulting
true peak (at most -1 dBTP), exact geometry, source/temporary identity,
disk capacity and cancellation before replacing the unpublished
assembly. Accepted chunk bytes, continuation parent receipts and
checkpoint settings are not changed. The new staging name is reserved.
An actual correction is recorded as `assembly_peak_guard` in the
output provenance. A previously retained incompatible output receipt
fails closed rather than being silently overwritten; it requires a
new output name. Source-based production cache identities already
include the composer implementation digest.

The exact-source regression includes the 12 overloaded joins, three
safe controls, disk refusal, cancellation, and synthetic render/resume
for both neural engines. The exact candidate `28252a667f331f7f07d2b74887b7c12ff7f7d9e9` passed
[run 47727606861](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47727606861): Linux 2198 PASS / 9 SKIP, Windows 2178 PASS / 29 SKIP,
real offline FluidSynth 41 PASS, physical disk exhaustion 3 PASS, no FAIL.
PR #2861 merged as `820a443013c3b350c5a3f0972252b1464d7f4900`. This addresses headroom only: it is not a
crossfade or proof of click-free, musical, or semantic continuity.
Single-window neural inference, the final multitrack mix, native
Windows inference, human listening and NVDA are separate gates.


### Single-chunk transitions (accepted donor source, 2026-12-07)

The previous guard was limited to multiple chunks. A real FFmpeg 7.1.5
component probe used 48 synthetic one-second PCM16 inputs at 24, 44.1, 48
and 96 kHz, with fade-in or fade-out of 1, 2, 3, 4, 5 or 8 samples.
All inputs measured approximately -1.25 dBTP. All 24 fade-in outputs
exceeded -1 dBTP (up to +0.33); the 24 fade-out controls did not require
correction. The existing constant-gain guard corrected all overloaded
outputs to at most -1 dBTP, preserving source SHA-256, frame count and
zero PCM rails. These adversarial short transitions are allowed by
MusicDirection; this is a DSP counterexample, not a model-quality claim.
The candidate meters post-fade single neural chunks with the same guard
and keeps no-fade single-chunk behavior and accepted checkpoint identities.
The production composer digest changes the derived cache identity. Sixteen
new real-FFmpeg synthetic-worker cases test fade/no-fade across both engines,
four rates and cancellation/resume. Exact donor candidate `f3bf00c34ad3ecd3a381b66b16edc318083c2849` passed [run 47735860029](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47735860029): Linux 2214 PASS / 9 SKIP, Windows 2194 PASS / 29 SKIP, native offline FluidSynth 41 PASS and physical ENOSPC 3 PASS; 0 FAIL. Native listening, NVDA and actual model fade output remain separate. Combined receiver CI is NOT_RUN until executed.


## Exact MusicGen float transport repeat (2026-12-07)

DONE — [PR #2901](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2901), exact qualification candidate `c167e8b2a2c23381cb15581c0c700c25cea40f75`, [job 146356529244](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47736141680/job/146356529244). Actual MusicGen-small CPU inference (AudioCraft `896ec7c47f5e5d1e5aa1e4b260c4405328bf009d`, 1.4.0a2; Torch 2.1.0+cpu; model `4c8334b02c6ec4e8664a91979669a501ec497792`, T5 `a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1`) used source gain 0.8; the runner reported four CPUs (OMP_NUM_THREADS=2, MKL_NUM_THREADS=2, OPENBLAS_NUM_THREADS=1). The verified manifest covered 32,888 files / 4,224,288,572 bytes, SHA-256 `2bb1109d3aaf576ac2f819be26125cedbffd58be30f2ffa0a3b05d73900bf8d0`. Actual 32 kHz mono float32 transport 64,000 frames; selected pre-guard true peak -7.03 dBTP, attenuation not required/applied. Final mono PCM16 96,000 frames at 48 kHz, -27.87 LUFS, -7.03 dBTP, sample peak 14592, SHA-256 `77a10769fbd752e5cf1639247bb36b9e775e5983c47e88f5590f012d95205f32`; 172.518 s, child peak RSS 3,552,536 KiB. No model or audio assets uploaded. This establishes transport and safe real output, not overloaded real MusicGen attenuation, long inference, musical quality, Windows/NVDA or commercial distribution. MusicGen weights remain CC-BY-NC-4.0. Qualification-only PR not for integration.

### Maximum procedural sound cue duration (component evidence, 2026-12-07)

The 600-second supported boundary was exercised with the exact source graph
from `bb0e468c6ee57f3c19fdde5fccc7a51a748237de` and FFmpeg 7.1.5 (seed 0).
All four independent component replays produced 14,400,000 mono PCM16
frames at 24 kHz with no samples on the integer rails. Input true peak / LUFS:
door -12.31/-29.67, click -9.04/-26.35, chime -6.94/-22.69,
noise -13.93/-29.51. The original batched probe timed out after the first
three completed results; noise was measured separately with the identical
command. Door/click/chime are intentionally decaying events with silence
thereafter; duration is file geometry, not sustained activity. This is
component evidence, not actual production-wrapper, UI, listening or NVDA
acceptance. The actual production regression was subsequently executed on both platforms. Use a separate bounded CI step, not the
near-timeout existing recovery step.

DONE — exact donor `4e78fd08b3d8ef3180e96ce02bc5884a66bd36da`, [PR #2930](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2930), [run 47748780338](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47748780338): Linux 2298 PASS / 9 SKIP, Windows 2278 PASS / 29 SKIP, offline FluidSynth 41 PASS, physical ENOSPC 3 PASS; 0 FAIL. The four maximum-duration production cases passed on each platform (Linux 25.47 s; Windows 54.72 s), with identical reported LUFS/true peaks and sample extrema across platforms; WAV container hashes differed. Production `music.py`, `ffmpeg.py`, `jobs.py`, `loudness_measurement.py` and `runtime.py` blob identities match receiver base `06d3649161b36395a937c751499fdffece5e78d7`. Receiver CI is NOT_RUN until executed. No listening, native UI/NVDA, or new inference claim.

## MusicGen float-only worker boundary

The pinned MusicGen worker writes IEEE float32 WAV. The parent now rejects a
PCM16 worker payload even with a matching receipt and complete geometry: source
samples may have been clipped irreversibly before requested attenuation. Only
float32 goes through the double-precision true-peak measurement and conversion.
The final cue and accepted continuation context remain mono PCM16. Checkpoint
`musicgen_float_peak_revision=2` refuses old revision-1 workspaces without
removing their saved files; choose a new output stem for a newly qualified run.
This change is a source contract, not a new inference or listening result.


## Integrated MusicGen: real post-Float32 short CPU receipt (2026-12-07)

**DONE — bounded inference and measurement evidence, not release acceptance.**
[PR #3051 qualification job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47828686441/job/146661534797)
checked out `b8d8fade6ce8c1422e5ed1402246b4c590ed8ab3`. All job steps succeeded;
`python -B -m unittest discover -s carr-library/scripts -p check_musicgen_qualification_measurement.py -v`
ran 7 tests, 0 failures. `musicgen_qualification.py render` used `unshare --net`
after acquisition, CPU Torch 2.1.0+cpu, AudioCraft 1.4.0a2 source
`896ec7c47f5e5d1e5aa1e4b260c4405328bf009d`, four reported CPUs and two
OMP/MKL threads. The six assets matched MusicGen-small revision
`4c8334b02c6ec4e8664a91979669a501ec497792` and T5-base revision
`a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1`. Full manifest: 32,888 files,
4,224,288,572 bytes, SHA-256 `d07043e66ddb63fd67d9ed3548d54e33de7d7efd937a5b2ab06bb941920debbd`.
The adapter published 96,000 mono PCM16 frames at 48 kHz (2 seconds),
-40.84 LUFS, -19.98 dBTP, sample peak 3283, SHA-256
`f787f357b6f0144c09eb749e0fb8cc40bf8792ef9a660e97059e98aff288aacd`;
110.982 s elapsed, child peak RSS 3,492,036 KiB. No audio/model upload.
The job logs are the primary evidence. On receiver
`6b815b4c40f8d8be356b6c61fac7425fc68b4178`, all five Git blob identities
for `scripts/musicgen_qualification.py` and `audio/{music,engines,ffmpeg,model_manifest}.py`
match the tested candidate; this is a source identity comparison, not a new inference
or full-tree CI verdict. Actual overloaded MusicGen attenuation, longer generation,
Windows inference, human listening and NVDA remain NOT_RUN for this profile.
Weights are CC-BY-NC-4.0, not the unrestricted commercial default; final package
rights and security qualification remain separate. The qualification-only
branch filter change need not be merged merely to retain this evidence.


## ACE-Step embedded Qwen weight identity and declared license (2026-12-07)

DONE — limited public metadata comparison against product source
`36eb9dc3223475cd795a15f0ea333a364c620c14`. The [ACE-Step package file listing](https://huggingface.co/ACE-Music/Ace-Step1.5/tree/main)
reported revision prefix `19671f4`, consistent with the existing full pin
`19671f406d603126926c1b7e2adc169acbcade22`, and the [publisher model card](https://huggingface.co/ACE-Music/Ace-Step1.5)
declares MIT and describes commercial use of generated music. These are publisher
statements, not an independent training-data or output-rights guarantee.

The product's pinned acquisition script records
`Qwen3-Embedding-0.6B/model.safetensors` SHA-256
`0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd`.
The [original Qwen publisher's weight pointer](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/blob/main/model.safetensors)
reports that same complete SHA-256, with file commit
[99cabfa1346cbf4ac8b0e73079bb2e286cff3a1f](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/commit/99cabfa1346cbf4ac8b0e73079bb2e286cff3a1f).
The [Qwen publisher card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
separately declares Apache-2.0. Preserve this independent component license;
do not treat the ACE-Step package's MIT label as replacing Qwen's license.
For any redistributed Qwen component retain the applicable Apache-2.0 license,
attribution and NOTICE if supplied, and record any modifications. Do not copy
private evaluation manifests into a release package.

Scope: matching published SHA-256 strings and declared licenses only. Exact ACE
revision web file pages and standalone Qwen LICENSE file were not accessible
in this review; no weight download or rehash was performed. Exact notices,
VAE origin and rights, tokenizer and dependency inventory, complete package
redistribution review, and generated-output review remain NOT_RUN. MusicGen
weights remain noncommercial and are not an unrestricted commercial default.


## 2026-12-07 — two-hour 48 kHz native and 120-second single neural acceptance

**DONE (bounded functional profiles, not release-wide quality).** The following
independent GitHub Actions evidence completed on 2026-12-07. The evidence ZIPs
were downloaded, matched to the published SHA-256 digests and checked for ZIP CRC
errors. Their embedded tested-commit receipts and measurements were inspected.
The archives contain text evidence, not the complete generated WAV or model weights.

### Two hours of actual native FluidSynth at 48 kHz

Exact tested source `13e1d0fa86522f372308b630487065c40f29c20b`, donor #3114.
[Linux native and source](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47889743770)
and [Windows native](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47889703484).
Both generated 225 chunks, reused four verified chunks after interruption,
assembled 345,600,000 mono PCM16 frames (7,200 s) and verified the final PCM
against the generated parts. WAV size 691,200,114 bytes; source gain 0.8.

| Metric | Linux | Windows |
|---|---:|---:|
| FluidSynth | 2.3.4 | 2.6.3 |
| Render seconds | 117.102 | 157.026 |
| Integrated LUFS | -50.06 | -49.64 |
| True peak dBTP | -32.82 | -32.41 |
| Clipping | false | false |
| Peak child RSS KiB | 77764 | NOT_RUN |
| Peak parent RSS KiB | 50592 | NOT_RUN |

Linux native: 41 PASS, then 1 long PASS and 3 physical ENOSPC PASS.
Windows: 12 SoundFont extraction, 32 native, 1 Unicode and 1 long PASS.
Source suites: Linux 1228 + 1092 + 18 PASS (9 SKIP); Windows
1227 + 1073 + 18 PASS (29 SKIP). The native Linux initial suite skipped
the separately opted-in long case. No failures. These are execution counts,
not unique tests or functions. Native WAVs are very quiet: the test qualifies
duration, integrity and resume, not final loudness or musical quality.

- Windows evidence artifact 16092615375:
  `cefdc17fe7312134b0e50a5171f688b8eb811f78826359373bfd19863b68fba3`.
- Linux evidence artifact 16092885134:
  `f41e4bb58dcfc852838f209338d2620228304c303307c2f0055f4eef1c11a624`.

### One genuine 120-second ACE-Step Turbo model call

Exact source `88800b98f14af2ff862a38fbcd7d27f849a2e0dd`, donor #3118,
[run 47890092113](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47890092113/job/146877688563).
Publisher checkpoint revision `19671f406d603126926c1b7e2adc169acbcade22`,
reviewed source `ca1e85fe9430179831e6bc6be790c332190a3866`,
PyTorch 2.10.0+cpu. Preflight 37,291 files / 7,930,558,359 bytes; exact
manifest `1c1f62fcebe3e5d790e5627bc945b34d20775c900e7272c29ba6478eb2fa6a66`.
Disposable 120-second profile has its own manifest hash
`fb398f8a942d37b6d8943cb17efe22c2d22b73e006c7ca2d6a2cb674aca64a51`.
Seed 77, tempo 123, gain 0.8, one call, 5,760,000 frames at 48 kHz;
stereo Float32 worker transport. Offline isolated network PASS.
Elapsed 1066.884 s, child peak RSS 14,459,056 KiB. Measured -17.92 LUFS,
guard input -0.92 dBTP, guarded output -1.20 dBTP, zero PCM rail samples.
Audio hash recorded in the archive; no listening verdict.
Evidence artifact 16093936396 SHA-256:
`1bf242532f2377d57782bf04a278e713570742e8d971f5e9a7719b6018bdf96c`.

These tests do not establish native Windows 120-second ACE inference,
multi-hour neural composition, prompt adherence, musical continuity, listening,
NVDA speech or redistribution clearance. Cancellation was NOT_RUN in this
particular single-call profile; earlier cancellation evidence remains separate.

### Remaining master peak quality gate

The independent [scene probe #2873](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2873)
distinguishes bypass rendering from explicitly requested loudness processing.
Do not declare sample-rail checks equivalent to true-peak acceptance:
the current production path measures both, but the hard refusal at final
publication is based on `measurements['clipped']`. Keep the explicit dry/bypass
semantics; resolve the proposed final headroom policy and qualification
without silently changing user-selected processing or rewriting existing
published material. The new native/ACE evidence does not close this gate.

The receive branch reuses the five exact donor test/workflow blobs;
this is not a new inference at the combined revision. Repeat source acceptance
on the integrated tree before whole-tree certification.

## Experimental ACE-Step right-outpainting source route (2026-12-08)

Candidate only: explicit manifest setting `continuation_mode: "right-outpaint-v1"`,
with integer `chunk_seconds` 10–115 and the existing 48 kHz Studio path. Omission
(or `"independent"`) retains the prior behavior and cache identity. This is not
a qualified new release profile. The existing pinned ACE-Step 1.5 worker uses
the original first-window text-to-music path; subsequent windows use a privately
staged, SHA256-bound final five seconds of the accepted parent PCM, right repaint
with explicit mask, and an aligned 10–120 s window (40 ms latent cells). The
worker must attest actual padding/mask execution; the parent rejects incomplete
or non-float PCM and discards the generated context prefix before existing
peak-safe conversion. Already accepted parent PCM is not rewritten. Checkpoint
records bind descendants to the preceding accepted digest. Changing profile
requires a new destination rather than silently reusing independent windows.
The default chooser is unchanged pending qualification.

Source contract and synthetic DSP only: the new source helper excerpt (1472
ASCII characters, FNV32 6a35dd9c) was checked locally against 2751 aligned and
5501 neighboring frame boundaries, 13 rejection and 4 accepted-profile cases.
Seven native FFmpeg 7.1.5 synthetic crops at 48 kHz were bit-exact and preserved
input bytes. No model was loaded. The dedicated tests
`tests/audio/test_res05_acestep_outpaint.py` cover geometry, fake-worker
attestation, parent context validation, cancellation, and resume chain
invalidation. Exact package CI and real two-window offline inference, subjective
musical continuity, native accessibility, and license clearance remain NOT_RUN
at candidate creation. The source change is intentionally not a release claim.


### Actual two-window Linux CPU qualification — 2026-12-08

Exact candidate `6c99be0c3d72d3f8e0b57f9f787d5cc0b8081083`: [inference run 48018063158](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48018063158), [source run 48018063081](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48018063081). Text artifact 16149052302 SHA256 `372b45ab30cc3302523a37aae56167bd65d2b046073144b1ce1c3b771dc97400` verified independently after download. Two 10-second windows, 960000 PCM frames at 48 kHz, -17.17 LUFS, -1.20 dBTP, 119.31 s prefix and 211.91 s resume, child peak RSS 14952160 KiB. Parent SHA linkage, offline namespace, cancellation, resume, rejected tempo/seed/disk-budget/weight mutation, and exact PCM assembly PASS. Test-only assets; listening, multi-hour neural composition, Windows native outpainting, NVDA and redistribution NOT_RUN. New combined revision requires its own CI.


### Integrated six-window offline qualification — 2026-12-08

**DONE — bounded functional inference, not a listening or release claim.**
[Run 48039314189 / job 147384136066](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48039314189/job/147384136066) checked out `16b01001166685b18788a60963b97a7e971fb255`; all steps passed, including 8 staging and 3 plan test methods. [PR #3305](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3305) merged as `5a53d29cbd3b29bef33007e7201954bc38a9b0c3`. Text evidence artifact 16161065374 SHA256 `2df8ee54fea692b4dc574ff81186dcf9c893fd05dffcd112c341e24c48c88e6a`; archive CRC rechecked. Six 10-second windows, five SHA256 parent links, three preserved chunks after cancellation; 2,880,000 mono PCM16 frames at 48 kHz, -17.27 LUFS, -1.20 dBTP, zero PCM assembly error. Prefix 850.809 s, resume 1063.337 s; child peak RSS 14,791,988 KiB. Distinct OS network namespace, rejected tempo/seed/disk budget/weight mutation, restored weight and exact assembly PASS. Manifest `83be40336d354e0830da12e7978133f299d654cf52ccf8cc1065e4180ac7fbb8`. Primary evidence explicitly marks musical continuity, listening, native Windows, NVDA and redistribution NOT_RUN.

Receiver comparison at `9c6d0d1808f56ad457b8ea8811296d339fa0c821`: four exact Git blobs (production music.py, qualification script, plan test and outpaint regression test) equal the tested candidate. This is not a new inference at receiver HEAD. Two-hour FluidSynth streaming and 120-second single-call ACE-Step evidence above are distinct from chained neural inference.

Next bounded candidate extends the existing plan to 12 ten-second windows, with cancellation after windows 4 and 8, verification of immutable prior checkpoints before both resumptions, and final exact PCM/peak qualification. The new profile is NOT_RUN until its own actual CI receipt completes. No product algorithm, default engine or installed application changes.

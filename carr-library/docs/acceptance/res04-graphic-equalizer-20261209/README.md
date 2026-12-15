# V3-05 fixed-band graphic equalizer

## Exact completed scope

The original V3-05 second bullet explicitly requires a graphic multi-band EQ
and accessible numeric controls with units, ranges, keyboard adjustment and
reset. The current effect editor had parametric equalizer steps and three voice
presets, but no fixed-band editor. This change supplies that missing route.

`audio/graphic_equalizer.py` creates ten ordinary typed `equalizer` steps at
31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000 and 16000 Hz. They use the existing
FFmpeg filter compiler, renderer, preset schema and project serialization. No
DSP engine, filter-string input, model, voice call or download is introduced.

The native effect editor opens a named numeric preset dialog in English or
Ukrainian. Each gain is bounded to -12 through +12 dB; Up/Down changes it by
0.5 dB. Reset makes all gains zero. Bypass retains nonzero gains while disabling
all ten steps. Zero-gain bands are explicitly bypassed, including upper bands
that cannot be processed at a lower source rate.

The existing renderer remains authoritative: an enabled frequency must be below
half the **actual input PCM rate**, irrespective of the selected output/device
rate. Unsupported bands are refused, never dropped or silently reassigned.

Opening or previewing the dialog changes no chain. The existing **Apply loaded
preset** action replaces only the selected pending role/master chain, and the
outer **Apply chain changes** action commits the ordinary draft edit. Cancelling
either dialog preserves its existing boundary. A complete matching graphic
preset can be reopened with its name, gains and bypass retained. Custom chains,
legacy omitted defaults, parameter ordering and the three existing built-in
presets are preserved; an unrelated custom chain opens a neutral candidate for
explicit review.

## Executed local qualification

**161 collected test cases passed; zero failures, errors or skips.** There are
no additional unittest subtests in this count. Six complete modules were run
from uninstalled source on Linux with actual local FFmpeg:

| Complete module | Passed cases |
| --- | ---: |
| `tests/audio/test_res04_graphic_equalizer.py` | 60 |
| `tests/ui/test_res04_graphic_equalizer_ui.py` | 16 |
| `tests/audio/test_effect_editing.py` | 34 |
| `tests/audio/test_res04_builtin_presets.py` | 9 |
| `tests/ui/test_res04_effect_editor_admission.py` | 23 |
| `tests/ui/test_audio_effect_editing.py` | 19 |

The new signal cases measure the decoded PCM independently: each band at both
-6 and +6 dB, a simultaneous three-band setting, distant-band preservation,
actual stereo master processing and exact frame counts. Neutral and bypassed
presets give the same output bytes as the existing dry route at all seven
supported output rates, including resampling from an actual 8 kHz source.
Invalid active bands are rejected against the source rate before native
processing or output creation. Source bytes remain unchanged.

Real preset file save/load, project JSON reopening, unchanged spoken events,
unselected roles, the current effect-draft lifecycle and the old built-in preset
records are covered. Controlled widget tests exercise numeric rejection, reset,
keyboard callback boundaries, retained gains, cancel, preview and explicit
application. These widget peers are not an actual Windows desktop or NVDA run.

Exact source/test/script trees, postimage Git blobs and SHA256 hashes, runtime,
processor identity, module counts and terminal raw receipts are recorded in
[local-acceptance.json](local-acceptance.json). Evidence files are hashed; the
failed predecessor logs/XML are also retained as deterministic gzip files with
their original uncompressed byte counts and hashes.

## Preserved predecessor failures

The first control run had 90 passes and two failures: the test widget peer did
not retain a button label supplied positionally. The peer was corrected; the
label assertion remained unchanged. The first combined run then stopped at
collection because the audio and UI modules shared a basename under pytest's
default import mode. The UI module was renamed. Neither failed run is counted
as final acceptance. The initial 59-case audio pass predates the additional
simultaneous-band case and is retained as predecessor evidence only.

## Required live qualification and remaining plan boundaries

The scoped `res04-receiver-graphic-equalizer.yml` workflow selects these same six
complete modules on Windows 2022 and Ubuntu 24.04. It records exact source,
tests and scripts, admits the pinned Windows FFmpeg runtime, refuses any skipped
test, and checks that tested code remains unchanged. It installs dependencies
only; the application remains uninstalled.

On Windows it additionally runs `windows_graphic_equalizer_smoke.py` in English
and Ukrainian against actual wx controls. That probe distinguishes its
programmatic native key events from physical keypresses. Its local status is
**NOT_RUN** because this execution host is Linux; the parent integration owner
records the eventual exact CI result separately.

This component does not close D04-B, D04-C or whole Plan 2. Physical microphone
and output routing, monitoring latency, complete keyboard/NVDA operation and
independent listening retain their own acceptance requirements. Synchronized
subtitle export and metadata/cover handling are separate original V3-04 clauses.

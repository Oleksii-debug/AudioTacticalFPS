> HISTORICAL / SUPERSEDED: the runtime-manifest protocol below is not the active integration after handoff 72e6a5c. See [current OmniVoice GGUF Studio route](../../KX47_OMNIVOICE_STUDIO_UK.md). Old tests and evidence remain tied to their original source; do not enroll this older schema in the current adapter.

# OmniVoice GGUF — local registration candidate (RES-01)

This source candidate reuses the owner-supplied UnifiedVoiceModel loader and
existing local-model manifest, local engine registration, voice registry,
private staging, verified input copy, bounded owned process, PCM validation
and atomic publication. It is not an installed-build or acoustic qualification.

## Runtime and private reference are separate

Prepare a reviewed local runtime directory outside the library. Its schema-1
LocalModelManifest uses engine kx47-omnivoice, protocol
kx47-omnivoice-gguf-a5bd24f-v1, and an exact revision, actual license and
acceptance flags. List the entire installation, including the chosen Python
interpreter, NumPy and native dependencies, with SHA-256 in files. The
adapter additionally requires these exact relative paths and pins:

- unified_model.py
- native/libomnivoice.dll, native/libc++.dll, native/libunwind.dll
- models/omnivoice-base-Q4_K_M.gguf
- models/omnivoice-tokenizer-Q4_K_M.gguf
- omnivoice_languages.tsv

The first six hashes are those in README.md beside this document. The
language catalogue is the owner-supplied file
handoff/resonance/source/multilingual-core/omnivoice_languages.tsv at the
KX-47 resonance-handoff source snapshot (SHA-256
0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27).
Its 646 declared language IDs include uk, en, ja and pl. Only a reviewed
subset of the catalogue may be selected in runtime.settings.languages.
This is declared coverage, not validated inference coverage. A runtime
manifest alone cannot be registered as a voice.

The exact runtime settings fields are protocol, python (inventory-relative
interpreter path), device (CPU or explicit Vulkan0 etc.), languages
(nonempty list of distinct catalogue IDs). No automatic fallback.

For source development, call
carr_library.audio.kx47_omnivoice.prepare_omnivoice_profile(runtime_manifest,
recording, transcript, destination, library_root=..., name=..., authorized=True)
with a consented 24 kHz mono PCM16 WAV of 1–30 seconds and the exact UTF-8
transcript. This is a provisional input bound for this adapter, not a quality
threshold. The destination is a new private directory, separate from the
library and shared runtime. No model copy is made. The resulting manifest
pins both reference files and the runtime manifest. Do not publish the
runtime, references, transcript or manifest with private paths. The runtime,
model, interpreter/dependencies and reference rights must all be reviewed
separately. The generated profile is marked personal/noncommercial.

Choose and review the resulting profile manifest through the existing Tools
> Local engine profiles dialog. Save the reviewed registration. The same
named voice ID is exposed through the existing registry for each explicitly
declared language; the scene uses its normal voice and language fields.
Only volume is advertised; nonzero rate and pitch fail closed. The current
source helper is not yet wired to a dedicated native WAV-import dialog.

Each synthesis stages the one reference and transcript, uses the pinned
loader bytes in an isolated owned child and publishes only validated 24 kHz
mono PCM16 output after re-admission. The shared runtime is hashed at
admission and again before publication. This is a trusted local runtime
boundary, not a native sandbox or a guarantee against a malicious concurrent
replacement of DLLs/model files during native execution. Python audit hooks
deny selected network/child-process actions, not all native network access.
The existing segment cache can consume the adapter's cache identity.
Cross-process reuse of extracted reference tokens, native cancellation
callback and resource pressure/latency require separate work. The current
child is cancelled via existing owned-process termination.

## Evidence, 30 November 2026

Base 355d8f893db21cbb4202af4ca9ed7bdccbc32b90. Adapter blob
bedabb2781fed795baa2e08452f1c71ba90c1b5f.

The isolated Linux/Python/NumPy test used the exact runtime_parameters and
reference_parameters fragments (3252 characters, FNV-1a 1ebbbeb1), and the
exact _WORKER fragment (1470 characters, FNV-1a 47e8dbf0). It used synthetic
manifest metadata, PCM WAV and an artificial loader, not the real GGUF.
The existing PCM-reading routine was copied with local-path resolution
stubbed. Command: python -m pytest -q in /mnt/data/res01-omnivoice.
Result: 24 passed in 4.08s (source identity, 9 runtime, 8 reference,
6 child-process cases). The child actually executed and emitted valid PCM
for the good synthetic case; rejected wrong script hash, NaN, wrong shape,
wrong sampling rate and empty audio.

The full package suite tests/audio/test_kx47_omnivoice.py is added but
NOT_RUN here: direct git clone fails DNS. It includes prepared profile,
registry reopen, same-reference two-language routing, gain, wrong weight,
wrong language/control and cancelled-publication scenarios. Do not transfer
the isolated PASS to these unexecuted integration tests.

Actual GGUF/DLL/loader installation hashes, real inference, independent
acoustic similarity/intelligibility, noise/clipping quality, multi-record
selection, long scene, actual offline native behavior, resource broker
integration, native UI/NVDA, and optional LoRA training: NOT_RUN.
No final compilation or installation has been requested or executed.


## Reference review hardening — follow-up

The 1–30 s geometry gate alone admitted silence and ambiguous RIFF files
(e.g. duplicate data/fmt chunks and inconsistent byte rate/alignment).
The adapter now reuses the existing strict WAV container/peak measurement
and managed-reference warning policy. Silence is refused. Quiet (peak < 0.01),
clipped (absolute PCM16 peak >= 32767), and short (< 3 seconds) references
require acknowledgement of the exact ordered warning codes. These are
deterministic signal/geometry checks, not speech detection, noise/SNR,
speaker identity, or acoustic quality measurements.

For the local source route, inspect reference_parameters(recording,
transcript), listen locally, then pass accepted_warnings=info['warnings']
to prepare_omnivoice_profile only after explicit review. Clean references
need no warnings argument. The warnings are recalculated on the private
staged copy, persisted in the revision-bound profile manifest and checked
again at registration/reopening and synthesis. An earlier experimental
manifest missing accepted_warnings must be prepared again after review;
it is not silently migrated or inferred to have been reviewed.
No private WAV, transcript, path, or warning acceptance is sent anywhere.

Isolated Linux Python tests using exact candidate reference functions and
existing wav_info, measure_peak, quality_warnings source excerpts, with
simplified verified_reader/local_path/file identity/cancellation helpers:
23 cases, before 21 failed/2 passed, after 23 passed (0.14 s). Cases include
eight malformed/silent references, eight valid geometry/peak combinations,
six invalid acknowledgements and cancellation. The before run includes
missing review/measurement contract assertions, not 21 separate defects.
The repository integration scenarios additionally exercise preparation,
reopening and manifest tampering; they are NOT_RUN here. Real native
inference, noise/clipping perceptual effects, SNR, Windows/NVDA and listening
remain NOT_RUN. The dedicated native import dialog remains open.


Additional isolated profile_parameters checks (synthetic manifest and runtime
loader, exact canonical digest, real synthetic reference files) exercise
current revision, missing/false/wrong-type/reordered acknowledgements and
valid re-admission. The peak scanner's RenderCancelled is translated to the
existing speech InterruptedError contract. The combined final isolated
selection reports 30 passed in 0.15 s:
python -m pytest -q test_reference_review.py test_admission.py
The full registered-engine tests and native dialog remain NOT_RUN.
The local source excerpts reference_parameters through _check_reference_review
(1931 characters, FNV-1a 6d5b7eba) and profile_parameters (1958 characters,
FNV-1a c3f5b575) were checked against the candidate readback.


## Publication identity and cancellation — follow-up

Base handoff 355d8f893db21cbb4202af4ca9ed7bdccbc32b90; prior
RES-01 candidate b507326bf3be97d48ffe2409da4039097a207ec1.
Profile creation now verifies the complete shared runtime after preparing
the private reference stage instead of verifying only before it, then checks
the runtime manifest again. The full hash scan still runs once per preparation.
A weight changed after the old early check is no longer accepted in this
controlled window. The profile and synthesis publication both compare the
selected destination parent identity immediately before atomic no-replace
publication, as in the existing OpenVoice worker. This rejects a replaced
parent observed at the check; it is not a race-free directory-handle sandbox.
An externally moved original stage may remain in the moved directory and
must not be automatically removed by traversing unknown replacement paths.
Cancellation at private profile publication now raises InterruptedError,
matching the existing speech operation contract.

The exact extracted prepare_omnivoice_profile and NamedOmniVoiceEngine.synthesize
bodies were executed in Linux with real temporary directories and synthetic
WAV and mocked runtime verification/worker/publication dependencies.
Before: 4 failed, 4 passed. After: 8 passed in 0.05s.
Commands in the isolated evidence directory: RES01_MODE=before python -m
pytest -q; python -m pytest -q. FNV-1a (UTF-8) before/after:
prepare dc9ac317/b1fce541; synthesize 0e7f02b5/4c046d3e.
Four package-level regression tests were also added to
tests/audio/test_kx47_omnivoice.py; execution NOT_RUN here (GitHub DNS).
No inference, actual model hash verification, native Windows/NVDA or
acoustic qualification is implied by the isolated result.


### Actual source identity (not installed assets)

Decoded the exact GitHub base64 source bytes, without newline normalization,
and independently calculated SHA-256 (implementation checked against the
standard SHA-256 of 'abc'):

- AudioTacticalFPS handoff 355d8f893db21cbb4202af4ca9ed7bdccbc32b90,
  docs/reference/kx47/unified_model.py, Git blob
  97a040169071fa5c84440853df65c98785e57338, 5763 bytes:
  cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc.
- Owner KX-47 resonance-handoff 00010261552b7868d61de503fd56a00a26b69d3b,
  handoff/resonance/source/multilingual-core/omnivoice_languages.tsv,
  Git blob 08c21639a6fba927c7116e6fdd9af4570adb1bd7, 16966 bytes:
  0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27.

Both match PINS. The catalogue has 646 distinct declared 2–3 lowercase
ASCII language IDs, all rows have four fields; uk, en, ja and pl occur.
This verifies the reviewed source, not the local installed runtime, GGUF
or DLL bytes. Historical Windows source evidence reports uk-reference
ja/pl WAV production, but this candidate has no real inference evidence.
No private reference or model files were copied or published.

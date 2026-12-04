# OmniVoice guided enrollment and declared language composition

This source successor composes the exact 11 language-catalog changes onto f171afe5ddf122f4dd0cb26081aee5ec95b1a545, preserving the installed preparation service, guided toolkit setup, packaging wrapper, all preparation tests and the 18 setup UI cases. The composition checkpoint is 808238a53fa52aa78ceb76e882bcd56a4124ab90.

## User flow

The existing OmniVoice registration entry reads only the selected toolkit's small manifest header on the UI thread. The fixed AVX2/FMA family must have the exact manifest identity, asset declarations, settings and acceptance flags. A missing manifest keeps the existing legacy toolkit path. A present but invalid manifest refuses registration. The actual manifest snapshot read is limited to 64 KiB, including replacement or growth after the initial metadata check; complete model-file hashing and runtime admission remain in the existing background job.

A matching prepared CPU toolkit offers a stock native language-choice dialog. Its default is all 646 declared engine languages. The alternative exposes a short explicit subset field, defaulting to "uk, en"; both modes preserve the selected codes in the real saved profile. The fixed toolkit selects CPU-AVX2 automatically. Legacy toolkits retain the CPU default and editable CPU or explicit Vulkan device field. No hundreds-of-codes default is inserted into an edit control.

The existing native field, folder and consent dialogs retain their modal behavior. Captions, explanations, accessible stock button names, status and outcome text follow the owning interface's English/Ukrainian language. The speaker-reference permission and personal noncommercial model consent remain explicit and default to refusal.

The library selection and its actual directory identity are captured before the dialogs and rechecked before admission, throughout preparation and SHA-bound registration, after work, and before displaying completion. The real prepare_profile call still returns the intended manifest SHA; EngineProfileStore.register must admit exactly those bytes. The wrapper uses only lease.cancelled and preserves the original FakeBroker-compatible lease API.

Destination paths must be local, use a valid new folder name, remain separate from the library, and not overwrite an existing directory. The existing private-stage and no-replace publication checks remain authoritative during the background operation.

The shared LocalModelManifest.load API accepts an optional max_bytes limit, validates that it is a positive integer no larger than the existing 16 MiB maximum, and passes that exact limit to the retained snapshot reader. Existing callers keep the same default. Both foreground family detection and the pinned background header recheck pass 65,536. Real ordinary file growth and replacement tests verify the limit after the initial metadata read; valid exact bounds, invalid budgets and unchanged larger-default behavior are covered in the same complete authority module.

## Resource bound

The existing enrollment reservation remains one CPU and 4 MiB of destination disk. Both runtime families cap the independent reference file at 2 MiB and require 3–30 seconds of mono PCM16 audio at 24 kHz. The transcript is bounded to 4,000 characters and 16,000 UTF-8 bytes; the generated profile stores only selected language codes and bounded metadata, not model files. The complete generated profile at the 30-second reference limit is exercised with actual file preparation and registration in the new source tests. This is an output disk reservation, not a claim about physical memory or native synthesis performance.

## Complete test inventory

The entire original tests/audio/test_res01_dialog_manifest_authority.py prefix is retained byte-for-byte, including all 68 legacy manifest-authority cases. Twenty-two additional test functions expand to 51 cases, for a planned complete-module count of 119. They cover real AVX2 profile preparation/registration and resource ownership, all versus selected languages, both interface languages, modal cancellation, busy/closed entry, metadata-only foreground work, changed source header, selected-library changes, actual copy cancellation, destination validation, and the maximum reference geometry.

The targeted successor therefore selects six complete modules:

| Module | Planned cases |
| --- | ---: |
| tests/packaging/test_prepare_omnivoice_avx2_toolkit.py | 42 |
| tests/audio/test_omnivoice_avx2_contract.py | 70 |
| tests/audio/test_omnivoice_avx2_admission.py | 51 |
| tests/audio/test_omnivoice_avx2_handoff.py | 22 |
| tests/ui/test_omnivoice_toolkit_setup.py | 18 |
| tests/audio/test_res01_dialog_manifest_authority.py | 119 |
| Total | 322 |

The changed enrollment module was absent from the historic full315 source union. Include this entire module and the new toolkit setup UI module, preserving every original315 module and all native/mixed obligations: the resulting full source union has317 modules.

These are planned counts and source review observations. No compilation, test execution, native model call, application build/install, GUI acceptance or listening was performed while preparing this successor. The earlier actual160 source result qualifies only exact f171. Qualification of this successor requires its exact selected source/controller identity; the full required source gate remains required for application packaging.

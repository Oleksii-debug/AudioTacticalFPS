# OmniVoice native language catalog successor — source only

This successor is prepared from product 55322328b7824457b1ae0cc0ab18bf90850d2daa through the narrow Windows fixture donor 9875e9e5b60df4e8b67b229e24942a02ec95f799. It contains no setup/dialog edits and does not move the toolkit preparation service. The independently reviewed guided setup donor f171afe5ddf122f4dd0cb26081aee5ec95b1a545 can be composed separately.

## Product behavior

The AVX2 family exposes every one of the pinned backend's 646 declared language codes. Names and order are copied from the exact native source table, with a complete code/name digest, a separate code digest, and the original source and MIT notice retained. The declared catalog API is:

- audio.omnivoice_avx2_languages.declared_languages(): immutable (code, original upstream label) pairs.
- audio.omnivoice_avx2_languages.declared_ids(): immutable code tuple.
- audio.omnivoice_avx2_languages.inventory_identity(): exact count and source/list digests.

These declarations can populate enrollment and saved voice choices regardless of the desktop interface language. They do not automatically change an existing saved profile's selected languages. A Ukrainian-only profile remains Ukrainian-only, with the same runtime identity and fixed assets.

The native worker requires its current sibling catalog module and compares every code and name in the actual loaded DLL against all 646 pinned rows before model initialization. A mismatch, different count, renamed or reordered row, missing value, unsupported selected code, or malformed returned value refuses the call. The parent retains its own catalog file through the owned child operation and requires the exact catalog identity in the native result before accepting the generated WAV.

The same ABI4, current application interpreter, baseline CPUID/XCR0 guard, two actual CPUs, whole cooperative memory pool, 600-second limit, eight steps, CFG2, seed19, six authenticated toolkit assets, and positive worker-family settlement remain required. Whole-pool reservation is cooperative admission; it is not an operating-system physical-memory or RSS cap.

## Qualification remains separate

The canonical 135-language qualification catalog is unchanged. Existing DeclaredLanguageBinding and RunEvidence retain their original roles. No generated qualification list, automatic locale mapping, speech-quality certificate, or 646-language execution claim is added.

The retained historical Ukrainian native execution belongs to the exact earlier 4658 controller and its earlier product consumer. It does not establish that this source successor or the currently installed application has passed. English and all additional declarations remain without an actual current-product native or listening result.

## Complete source tests

The existing four complete test modules remain in the required inventory:

| Complete module | Planned cases |
| --- | ---: |
| tests/packaging/test_prepare_omnivoice_avx2_toolkit.py | 41 |
| tests/audio/test_omnivoice_avx2_contract.py | 70 |
| tests/audio/test_omnivoice_avx2_admission.py | 51 |
| tests/audio/test_omnivoice_avx2_handoff.py | 22 |
| Total before the separate guided setup composition | 184 |

All earlier cases remain. Additions cover the complete original table, every actual enumeration slot using inert native function fixtures, incompatible code/name inventories, bound request languages, catalog result tampering, persisted all-language registration, canonical qualification separation, and real registry/resource dispatch to a deliberately stopped worker boundary for Ukrainian, English, and two three-letter codes. An existing Ukrainian subset still refuses unselected English.

The original Windows archive spelling and oversized pytest ID corrections remain. The separate guided setup donor adds one preparation case and 18 UI cases, giving 203 cases across those five modules after exact composition, subject to actual collection and execution.

No Python compilation, source tests, native model execution, application build, install, GUI acceptance or listening was executed while preparing this donor. Every count above is a planned complete-module count, not an observed verdict. Rebind the required full source controller to the exact composed product, source tree and complete modules before interpreting any later result.

The original complete Windows failures for f41 and 553 remain retained in evidence donors 8e7ef7fe4d7eb91906870c3ce30ec165ec252ccb and 95b62e32159e55effc513103b0035c31fb6b7746. The independent res10 process-death corpus access violation remains unresolved by this language change.

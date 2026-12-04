# Hy applicability after canonical reconciliation

**The completed ordinary Hy qualification remains valid evidence for the unchanged translation component. The reconciled application is a larger, changed source tree and still needs its own build and installed-origin qualification.**

## Exact identities

The actual successful execution remains application `7244551aecb0d0bb32792c63ffa5f1738a0d3a4c`, tree `0c6388b7b069b8ae7b3dc1cf812ad5dcd5a988d0`, control `c886e7021527d247d87379931fcc353375005c1e`, run **47211456501**, job **144629650850**. It completed 45 application POSTs (18 English→Ukrainian, 27 Ukrainian→English), 136 native calls, 45 strict EOS results, pause/reopen/resume, and 12 verified exports. Its installed identity check covered **471 Python files**.

The original 28-file proof remains at `carr-library/docs/acceptance/hymt3-installed-c886-positive-20261203/` in proof commit `d41239179c4721333746ea76b1a884621295c9ab`. Root's independent original-artifact review is blob `cec3246fe736d5048d9268326f7017e5c0cccf07`.

This source comparison is against public candidate `c7a86a17466adc597a0a5f5102e12483cacb188a`, tree `3c1ce3ad2c7636be72bc9ff2cc90ee2984874b2f` (same tree as local candidate `bbe8c13f60d4eece623e5f7f3bd724293078cf72`). The intermediary frozen source is `afa9bf03f8ed3964d5edc1114d731d5479740e05`. No model, application or test was executed for this comparison.

## What remains exact

All **42 explicitly listed Hy-related files** match actual 724455, frozen afa9, and the reconciled candidate. They include the TranslationService and saved-job schema, fixed **512 UTF-8-byte schema-6** policy, historical-schema handling, profile/preset and ordinary translation UI, transport and exports, fixed setup/CMD entry points, bridge, native protocol, original five-asset lock, process ownership, and the unchanged full ordinary probe. The dedicated English/Ukrainian guides also match.

The model remains `hy-mt3-7b-q8_0-llama-cpu-1`, exact Q8 bytes/SHA and native runtime pins unchanged. The existing supervised machine-translation acceptance, retained known errors and review-required notice remain unchanged; this receipt makes no new linguistic assessment.

**Ten of the original twelve shared inputs remain exact**, including the 55-dependency lock and SBOM, physical Python 3.11.18 archive pin, installer, source-wheel verifier, Hy helper/protocol/bridge/lock and package declarations. The builder changed to include the new owner setup sources. `ci_check.py` changed only its already-reviewed diagnostic-watchdog selection for one unrelated Windows 3.11.9 source test; its 2,542-byte `INSTALLED_IDENTITY` string remains exact (SHA256 `0de42fa9e89cc31d86323b96ed7034c02137d78e703f81c0b0ad754b0d2b3ad2`).

## Why whole-source equality no longer applies

| Component | Historical | Reconciled | Old files still exact | Modified | Added |
|---|---:|---:|---:|---:|---:|
| bootstrap | 22 | 22 | 22 | 0 | 0 |
| packaging | 130 | 134 | 128 | 2 | 4 |
| runtime | 525 | 528 | 518 | 7 | 3 |

Thus **668 of the historical 677 component files remain exact**; nine existing files changed and seven were added. The candidate has **684 component files**. Its declared installed Python inventory is **459 application +15 bootstrap =474**, so the historical 471-file proof does not certify the three new modules.

The finite changes are:

| Paths (relative to `carr-library/`) | Effect |
|---|---|
| `src/carr_library/audio/runtime.py` | Adds verified owner-local FFmpeg discovery; explicit selection and existing bundled-runtime checks remain. |
| `src/carr_library/reader/live_speech.py` | Corrects language retention at narration chunk boundaries. This is separate from translation chunking. |
| `src/carr_library/ui/federated_search.py` | Adds native checked-state/caret accessibility and retains delivery modal/visible-label guards. |
| `src/carr_library/ui/{live_reading,reader_labels,reading_desk,reading_shortcuts}.py` | Completes reading localization and preserves reading-position/modal guards; `reader_labels.py` is new. |
| `src/carr_library/transcription_setup.py`, `src/carr_library/ui/{transcription_setup,transcription_dialog}.py` | Adds explicit supplied-Whisper preparation and its UI while retaining subtitles and saved-output behavior; the two setup modules are new. |
| `packaging/{build_windows_bundle,create_delivery}.py` | Seals the added setup payload and supports explicit owner/complete delivery, retaining the default two-archive path and existing transfer/readback guards. |
| `packaging/{SetupOnThisPC.cmd,assemble_owner_delivery.py,local-install-helper.lock.json,setup_local_install.py}` | Adds the finite owner-install route. Hy's separate setup/helper/model lock is unchanged. |

Full exact before/after blob identities, all 42 matching paths and all 12 shared inputs are in `applicability.json`. Runtime overlay `49828fe5af951a16076ac8494d0be7468575d339`, packaging overlay `39fe0e700b655f0827e25433029c381d11198531` and CI/docs overlay `dcf6bef4dee93c4c421b68b74b2fda8c194cf85a` define the reviewed changes.

## Remaining qualification boundary

No additional Hy inference or translation regression is identified from these exact deltas. Import's current joint scope already exercises the changed source-wheel, bundle/staged-wheel, delivery/owner setup, local audio setup, reader/MSAA/localization and transcription-setup seams. Its observed fixture correction remains separately owned; this receipt does not relabel that run.

The new producer must seal and verify all **474** declared Python files and its changed setup payload through its current build/installed-origin and native acceptance. That responsibility is distinct from the completed historical Hy component result. This receipt claims neither Hy execution inside a private ZIP, whole-bundle/ZIP identity, new-candidate installed execution, nor acceptance of changed native UI behavior.

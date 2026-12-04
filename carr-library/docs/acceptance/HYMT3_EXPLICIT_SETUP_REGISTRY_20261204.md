# Explicit Hy3 preparation and separate engine registration

## Scope

This isolated source candidate starts from application commit
75ffb29717a42551e1d248a17be595ac572446fc, tree
91200dafa2634699c4347e22eeb56348857ebe52. It can compose with the independently
reviewed translation-to-reading-copy handoff
88a654dab677a8b91b4dcb62ed0404ec771325c8 without overlapping its files.

It adds the explicit user-facing preparation route and generic registry seam
for engine family `hymt3-draft`. It does not add this family to the speech or music
sets, select a transcription runtime, change an existing translation selection,
increase resource limits or run inference.

**Preparation status: source only. Tests have not been executed. No workflow,
branch, build, installation or model run is included.** The implementation
requires the separately owned fixed Hy3 runtime/setup backend before product
composition. The isolated source is not a complete runnable Hy3 product.

## User route

The Tools menu gains a distinct “Set up Hy3 translation” action and a localized
command-search entry. A selected library and idle main executor are required.
The native dialog displays the fixed model/runtime/notice descriptions and
download size supplied by the installed backend. It shows the configured pool
floor of at least 9 GiB and exactly two CPU slots, and explains that this policy
does not measure free RAM. “Tasks and resources” opens the existing explicit
resource editor; preparation does not raise its allowances.

The user chooses an existing local parent folder, a new folder name and a
translation profile name. Existing destinations, portable filename aliases and
destinations overlapping the library are refused. An initially unchecked
licence-and-review acknowledgement is required. Opening the original notice
folder is a separate explicit native action; no URL, hash, model file or runtime
command must be supplied manually.

The real `TranscriptionSession` dispatches preparation through the existing
main-frame worker. Stop uses its actual cancellation path. Closing waits for the
entered operation to return before releasing the modal. Captured library object,
path and directory identity are rechecked before work, through backend
cancellation/progress callbacks and before completion. The selected parent and
notice directory identities remain bound too. Late progress or completion cannot
publish success into a closed or different operation.

The paired backend result must carry equal exact 32-hex engine/provider IDs,
the requested normalized name, a manifest within the captured new destination,
its exact-format digest and quality `MACHINE_DRAFT_REQUIRES_REVIEW`.
The result points the user to explicitly choose the new connection in Translation
and use the existing Review/edit reading-copy action. It does not approve the
meaning of a result or change defaults.

Manual registration through Local engine profiles remains distinct: its outcome
says that a separate Translation connection is required and that guided setup
prepares the pair. Speech/music/ASR instructions and filters remain unchanged.

## Backend interface and responsibility

The independently implemented `assistant.translation_hymt3_setup` interface is:

- `plan(library_root)`: a read-only fixed mapping with `model`, `runtime` and
  `license` display strings; exact positive integer `download_bytes`,
  `min_memory_bytes`, `cpu_slots`; absolute local string
  `notice_directory` and `default_output`.
- `prepare(output, *, library_root, name, accept_licenses, cancelled, progress)`:
  owns fixed acquisition, file hashes/notices, resource reservation, cancellation,
  publication and readback of both registrations. Progress uses
  `(done, total, message)`; total zero is a phase label rather than a percentage.
- The result has exactly `runtime_profile_id`, `provider_profile_id`,
  `manifest_path`, `manifest_sha256`, `name` and `quality`.

Only the two generic family allowlists change. `EngineProfileStore.inspect`
performs its existing local-root and trusted-weight admission, then dispatches
this family to `assistant.translation_hymt3_runtime.inspect_manifest` before
the generic asset verifier. This lets the fixed adapter admit the configured
whole-pool reservation and two CPU slots before its large model hash reads.
The backend returns exact positive integer `files` and `bytes`; cancellation
and library identity are rechecked before the existing `ReviewedEngine` is
returned, with `shared_runtime=None`. No new registry or provider schema is
introduced here. ProviderProfile remains the existing eight-field contract.

## Complete source contracts

Three complete modules declare **81 cases**, pending actual pytest collection:

| Module | Whole methods | Declared cases |
| --- | ---: | ---: |
| tests/test_hymt3_engine_registration.py | 11 | 17 |
| tests/ui/test_hymt3_setup_dialog.py | 18 | 34 |
| tests/ui/test_engine_settings.py | 19 | 30 |

The existing engine-settings module retains all 15 original methods and 24
cases. Only its existing menu inventory assertion gains the eighth command; four
appended methods add six cases.

Registry contracts use real manifest/registry files and an explicit inert seam
for the large-model verifier. They exercise resource refusal before generic
hashing, root/trust admission, malformed verifier receipts, cancellation/root
replacement, reopening a mixed registry and actual speech/music/ASR exclusion.
The old generic verifier is exercised with a real bounded fixture.

UI contracts construct the actual new dialog and bound handlers through native
widget substitutes. The real shared session and finite ordinary threads cover
entered Stop, close-before-entry, settlement, changed library/parent directories,
late callbacks, explicit notice/resource actions, captured consent/name/folder,
existing destination preservation and malformed result/progress refusal.
Neither module represents an actual model download, installed registration,
native Windows widget, translation-quality or runtime proof.

The full composed product source gate must also retain existing model-manifest,
runtime-settings, transcription-session, operations, menu/localization and
translation regression modules. This isolated 81-case scope does not qualify
the separately implemented Hy3 backend or replace that full gate.

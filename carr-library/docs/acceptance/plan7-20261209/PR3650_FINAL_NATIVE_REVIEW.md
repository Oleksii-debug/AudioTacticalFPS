# PR #3650 final independent native review

**Accepted for the selected-provider and deferred handoff scope.** Exact source `ec9873735bf430844dfb60e065ccb4f0c76963b3` is merged as `1dc36873ecc8d3f612ef766e68e084461a3c273a`. This review changes no release-control state and makes no whole-Plan-7 completion claim.

## Primary results

[Main run 48331340299](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48331340299): all four required jobs SUCCESS. EN native job `148400375445` and UK `148400374120` each complete **223 checks, 146 keyboard actions, four explicit consent decisions and four NVDA generated-text observations**. Linux source job `148400374911` passes 1,171 cases; Windows `148400374681` passes 1,163 strict-runner cases, six applicable publication cases and 60 credential cases: 1,229 total. No applicable failures/skips.

[Handoff run 48331340387](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48331340387): Windows `148400375560` and Linux `148400375008` both SUCCESS. Each OS passes 24 required suites: 676 cases plus 78 subtests, followed by 45 credential cases; Windows additionally passes 29 native Vault cases. The actual Windows probe completes all eight EN/UK × unchanged/changed/removed/library_changed cases. It uses programmatic native selection/button events; its own NVDA and physical-keyboard fields remain NOT_RUN.

| Original artifact | ZIP SHA256 |
| --- | --- |
| EN native `16300630302` | `295ebae7289403d7b6e4794c52d49e50a9f884f3a8f1606e62430b2b49db01b1` |
| UK native `16298247285` | `66be032aedee9c9c65295da7c1c4cd8273fdc973807e25c9ffac81d02213db49` |
| Windows handoff `16300452122` | `4ba0c26245d91d1175d9a1e18b98e7cc7f82f49a3a9f54f07f316006cd8530dc` |

## Independent primary verification

Both native ZIPs were downloaded and rehashed. All **284 loaded Python-source blobs and 11 namespace paths per locale** match the exact commit. The native probe SHA256 is `128a7e0da49497a7524bf636ad02c04cadb69c9130eb5c4457d0d03dca5582c8`. Recorded speech and consent entries match the original transcript, including the fresh event-index, sequence, performance-clock boundary and owned application/NVDA process identities.

At both original and restored derivative reviews, in both languages, the raw NVDA input log records **Ctrl+Home → NVDA+Down → plain Tab**. Each review has eight accepted key edges on eight distinct native-loop ticks, including both modifier releases. The older retained Ctrl/NVDA navigation gestures are absent. Source review confirms reuse of the already qualified NativeReadAll helper, checked key-edge acceptance and cleanup of only attempted owned keys. Existing predicates and deadlines remain unchanged.

The full route preserves second-profile selection, default-No refusal, exactly one owned numeric-loopback GET and one exact POST, zero requests to the unused profile, one completed zero-estimate ledger record, six identical restored payloads and only the declared ledger-bound→checkpoint-only provenance change. Historical queued execution is refused. Both exact desktop HWNDs retire through production Close with progress/timer closure; the owned NVDA process stops.

The separate handoff artifact has 88 flushed checkpoints, eight completed scenarios and final qualification_complete/result_count=8. All **77 Python modules and nine namespace paths** match exact source. The unchanged EN/UK cases open only the selected-profile translation modal after the old settings HWND has disappeared; changed/removed/library-change cases finish with no dialog and the expected localized refusal. Intermediate hidden old settings windows are recorded honestly before final destruction. All observations retain matching host/native/wx parent handles, process and GUI-thread ownership. No background job or provider transport attempt occurs. Case durations are 0.218–0.469 seconds within the unchanged 20-second bound.

## Source and merge compatibility

The ec987 correction changes exactly two probe/test paths. Independent strict local review passes 100 selected-route contracts plus 69 existing owned-NVDA contracts (48 subtests), zero failures/skips.

Direct ec987→1dc comparison preserves all provider/translation implementation, selected-handoff probe and NativeReadAll bytes. The entire product source tree changes from `43d4a9dd103187c0d2f3ec552f8c220ee33a8e72` to `8ae24c8a1e23ca7375f51cb8e8bb29a9461bb250` only through `ui/narration_editor.py`, new `ui/narration_editor_labels.py` and `ui/studio_dialog_language.py`. Therefore the carried verdict is the reviewed provider scope, not an identical whole-product-tree execution claim.

## Retained failures and criterion scope

Earlier e437 run `48329233578` retains EN job `148392757588` **FAIL** from retained NVDA modifier / close-target timeout. Its UK job remains SUCCESS with the previously documented retained-Control input limitation. New exact ec987 evidence supplies the corrected actual result; no historical outcome is rewritten. Earlier e437 eight-case handoff run `48329233647` remains accepted.

The formal D14-C criterion requires the common candidate's optional route/offline alternative, permissions, privacy, recovery and accessibility. It permits explicit compatible carry from accepted ordinary #3635/#3633 scopes plus qualification of changed handoff behavior; it does not introduce an additional mandatory observer or physical-keyboard criterion. ec987 now independently provides the stronger selected-translation route in both locales. Original feature completeness and remaining common-candidate integration still require their own evidence.

This probe uses actual NVDA generated text with the silence synth. Vendor accounts, paid execution, inference/linguistic quality, human listening, physical input and final build/install are not claimed. Backup initiation is through the production service API and historical reopening is native; this does not replace the separate D15 Save All criterion.

The complete per-locale hashes, event sequences, eight HWND cases and run metadata are in `PR3650_FINAL_NATIVE_REVIEW.json`. Public primary-review receipt: [PR #3650 comment 7555641132](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3650#issuecomment-7555641132).

Final exact handoff readback: [PR #3650 comment 7555834108](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3650#issuecomment-7555834108).

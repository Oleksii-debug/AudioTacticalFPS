# Translation result to original-preserving reading copy

## Scope and status

This source-only candidate is based on application commit `75ffb29717a42551e1d248a17be595ac572446fc` (tree `91200dafa2634699c4347e22eeb56348857ebe52`). It implements the reusable review/edit handoff requested after the Hy-MT3 native protocol review. It does not register Hy-MT3, launch a model, change provider routes, alter a job schema, or claim semantic accuracy.

The native Hy-MT3 protocol originals and separate semantic decision remain at proof `aace423abba72883729b5e40e272dc8a8e1c77d1`. General unattended translation remains unaccepted. The implementation here is useful for any currently installed translation adapter: a complete machine result becomes a separately editable reading copy while its source job and machine receipts remain unchanged.

Implementation and tests have been source-reviewed only in this environment. **Execution: NOT_RUN. No workflow, ref, build, installation or model run is included.**

## User-visible behavior

The translation workspace gains **Review/edit reading copy** (with Ukrainian wording). The action is enabled only for a complete result actually displayed in the workspace. The existing shared application worker reads that exact job under its original job lock. A canonical digest binds every saved job field and receipt; if the displayed logical job changed, the handoff refuses and asks the operator to reopen the current result.

The existing reading editor opens with the original text in its existing read-only pane and the raw machine result in its editable pane. The initial machine revision is labelled unreviewed and records the source job ID and canonical checkpoint digest. The original job remains the authority for its exact receipts. The handoff returns an immutable value containing the job, source and raw machine digests, with semantic approval and quotation authority both false.

Each action creates a distinct unsaved project ID. It does not look up or reset an earlier project. Existing editor autosave, confirmed save, undo/redo, separate export, save-all and original-digest checks continue to own the editing lifecycle. A repeated action therefore preserves any previous user edits. If the model returned source-identical text, the ordinary editor's no-op revision behavior is preserved; the unchanged source job still retains that machine result and the handoff does not turn it into approval.

Reviewing a complete archived/restored result does not rebind its old library, account, ledger, runtime or request permission. It does not send another provider request. Resuming incomplete work still uses all existing binding and ledger guards.

The new handoff respects the editor's existing 8 MiB text and 32 MiB project limits. A larger valid translation may remain readable/exportable through its original translation job while this editor action refuses; the limits are not raised and the receipts are not truncated. The existing editor's chrome is reused as-is; this checkpoint localizes the new translation action/messages, not the entire pre-existing editor.

## Source seams

- `src/carr_library/assistant/translation_review.py`: pure validated job-to-reading-project construction, immutable handoff fields, logical-job digest and cancellation checks.
- `src/carr_library/assistant/translation.py`: one `review_draft` method under the existing `TranslationStore.lock`; no provider/ledger re-admission or new inference.
- `src/carr_library/ui/translation_dialog.py`: captures the digest of the displayed complete job, dispatches through the existing `frame.run_job`, rechecks dialog/library/selection liveness, then opens `ui.narration_editor` with `NarrationStore`.
- `src/carr_library/ui/translation_labels.py`: English/Ukrainian action and refusal text.

The existing `reader.narration` and `ui.narration_editor` bytes are unchanged. The explicit setuptools `carr_library.assistant` package already admits its direct Python modules, so the new helper follows the existing wheel inventory rules; no new package-data rule is required for this helper. All current profiles, language inventories, defaults, budgets and native runtimes remain unchanged.

## Complete source contracts

The new `tests/assistant/test_translation_review.py` contains **15 whole test methods / 24 declared pytest cases**. It uses real translation files, the real ledger and checkpoint validators, real reading-project saves, and an inert local transport. It covers:

- complete Unicode/paragraph/source and machine receipt preservation without another provider call;
- actual saved user edits surviving repeated distinct handoffs;
- offline restored-result review without reusing old request authority;
- queued/running/paused/attention refusal and forged complete/pending refusal;
- corrupted original or receipt bytes, stale valid jobs, invalid or wrong job digests;
- cancellation before and during the actual saved-job read;
- the actual unpatched 8 MiB editor limit using valid bounded synthetic translation responses;
- source-identical machine output without semantic approval;
- immutable snapshot behavior and missing-job refusal.

The entire prior `tests/ui/test_translation_locale.py` remains an exact prefix. Its six old methods / ten declared cases are retained. Four appended methods / five cases execute the complete production translation construction and handlers through the established controlled-widget fixture. They cover both UI languages, an actual reading-project save/edit through the handoff boundary, repeated distinct projects, stale-job refusal, queued work after dialog close, and paused-result refusal. The editor UI entry point is an explicit inert boundary in these cases; they do not claim real Windows widget or NVDA execution.

The two complete files therefore declare **39 pytest cases**, before actual collection. Existing translation service, GUI lifecycle and narration-project suites also remain required regression scope when this candidate is executed. No old test body was removed or shortened.

## Subsequent Hy-MT3 integration remains separate

The next product step still requires a distinct typed two-wire adapter under one approved logical operation; exact owned model/runtime/notice admission; the existing cooperative resource broker; positive whole-family Stop settlement; bounded raw receipt retention; fixed setup and installed-package inventory; and the accepted native recipe and time/token/thread limits.

In particular, the current 4 GiB saved memory policy must not be raised automatically or described as measured free RAM. A fixed 8.7 GB model profile may explicitly refuse insufficient policy until the operator configures capacity. Opening this editor is not a substitute for that implementation or for independent model quality.

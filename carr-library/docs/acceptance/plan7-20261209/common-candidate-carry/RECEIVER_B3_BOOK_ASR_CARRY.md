# Receiver managed-book and supplied-ASR compatibility

## Decision and exact boundary

**ACCEPT_SCOPED:** preserve the existing D03, D15 graph/recovery and two functional-route acceptance across the four production changes received between `ca8e82a2c35629116151258cfc02b3a34f2d229f` and `b3c94764ea2e319377d1a246be7eb448cfd10402`. This extends the existing 84049/ca8e source carry; it does not rename old execution receipts or elect the whole plan.

The receiver production tree changes from `0f38a2edb70afd2e904844f14021fa46ea4982e1` to `8fb861a4d10ce866feb0887e8c8ea69568e1b9fb`; both have 566 production files. The exact target Git tree is `7ecd572801475d0a0cfe92f4408575dec3dda27e`. [The companion receipt](receiver-b3-book-asr-carry.json) contains the exhaustive ten-path delta, four production postimages, primary log summaries, artifact metadata and dependency projections.

| Production path | Qualified postimage | Effect |
| --- | --- | --- |
| `audio/book_audio.py` | `0268966958746b8267530ec8c91647c69b3dd544` | Carries an optional pure Stop query through retained completion, the built-in renderer and export. |
| `audio/book_batch.py` | `5dd2fd31cc214f1928cc4317d8bb9af13415726e` | Forwards the same query through the batch wrapper and retains existing saved-state/acknowledgement behavior. |
| `audio/book_export.py` | `c59504a00a0614b8058b84948ad5a214cb830014` | Uses the existing pure lease query for accepted-source, retained-output and new-output byte validation. |
| `transcription_setup.py` | `c388e89d32d18d24eb94c08c69840c61a6ff3991` | Corrects only the pinned hash of the already shipped supplied-ASR helper. |

## Existing managed-book primary proof

[PR 3716](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3716), source `cfbfb8449fc87b9f6fc08546ec6aeddc16b385ef`, ran [48348529123](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348529123). The primary [Windows 148462268140](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348529123/job/148462268140) and [Linux 148462268687](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348529123/job/148462268687) logs were independently read. Each reports all four complete modules: error receipts 21, book batch 33, Unicode export 30 and admission 28 — **112 PASS, zero failures or skips**.

Both new managed FFmpeg/ToneEngine cases pass on both OS runners. They stop inside actual fresh or retained content validation, require that the pure query does not invoke an ordinary observer, refuse unpublished output/staging, preserve previous data and complete the later resume. These receipts retain their original source, dependency and runtime identities. Artifact hashes in the JSON are primary API metadata; no new ZIP download or execution is claimed here.

Full source review confirms that only six methods/functions change. All remaining named methods in the three modules are AST-identical, including saved inventory, plan/fingerprint construction, review, duration metadata, error-receipt retention, output naming and provenance. All current audio and operations production blobs match the qualified cfb donor. Existing `_cancellation_queries` and `_lease_content_query` preserve the same lease time bound and keep ordinary observers outside final byte validation. The injected renderer protocol stays compatible.

## Existing supplied-ASR primary proof

[PR 3698](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3698), source `82f50473d16debc1edce405d581a070c7eb1b48d`, ran [48348227672](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348227672). Its actual [Windows 148461187028](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348227672/job/148461187028) and [Linux 148461186579](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348227672/job/148461186579) primary logs each show setup 39, bridge 7 and UI 9 — **55 PASS, zero failures or skips**. The open-reader case keeps the actual Windows/POSIX semantic distinction instead of skipping an OS.

The sole product change replaces an obsolete helper hash. I independently hashed all 31,633 bytes of unchanged Git blob `4e4e7913cb6c98b337eb15e8d34d5f06d0d8c659`: SHA256 `6dbcef69ae4b274a4a30ef9e23b299a0a1c253c6de62f71f08eb424eb8f409ac`, exactly the new pin. No setup function, size/admission guard, model, core ASR service, receipt or backup schema changes.

## Accepted called paths and common composition

The D03 script/director route retains its original renderer, managed-project and model implementations. The inspected D15 actual public graph qualifiers and complete-graph/crash fixtures use `StudioController/render_project` and `TranscriptionService`; they do not call these managed-book run/export methods or local supplied-ASR setup. Book plan/store encodings and metadata validation are unchanged, as are public-runtime preparation and the relevant transcription service/receipt/export/backup paths. Saved state, source identity, citation, backup/merge and restored-authority contracts remain intact.

The companion projection records 38 explicit shared dependencies from ba9: 37 whole blobs remain unchanged; the sole changed one is the qualified setup pin above. All seven existing test modules and both supplied setup helpers match their original qualified donors. The accepted common 02e native production remains byte-identical to ba9; this report supplies a bounded bridge for receiving these four later postimages. It does not claim that receiver b3 already includes every pending common provider component.

## Finite extension through receiver 6fa

**ACCEPT_SCOPED** also covers the three further production postimages through `6fa7fd8b1507c0aa5cd02819dcc168386eca6d74`, Git tree `7d9cbc6da55d9a2633c12d929224bc23f6824063`, production tree `54ea66d932e9399e9e6d91f390bcf423c98232d3`. The two earlier boundaries remain explicit in the JSON; no full-tree equivalence is inferred.

| Additional production path | Exact postimage | Compatibility |
| --- | --- | --- |
| `ui/book_batch_dialog.py` | `343d42d0aa287454e9069b9f452846b5afcea88c` | The one changed method forwards `content_cancelled=self.stopped` to the already qualified book ABI. The other 43 methods are AST-identical. `stopped()` reads events, closing/alive state and captured library/scope identities; it invokes no GUI method or arbitrary observer. Approval, guard, choices, cancellation action and progress remain unchanged. |
| `audio/voice_profiles.py` | `50e74ee3c855934d9ec7949e51ade89bf665533b` | Only `ManagedVoiceEngine.synthesize` changes; 42 other methods remain AST-identical. It binds the already validated PCM digest and native change time through the existing no-replace publisher. |
| `runtime_settings.py` | `004f847a5147fb2d7e398dba785b04cea36e23e0` | Only `_ProfileSpeechEngine.synthesize` changes; 31 other methods remain AST-identical. The same output check supplements, and preserves, current-registration/revocation checks. |

[PR 3714 source run 48348246954](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348246954) at `0411dc825557868d997dc2dcf28e7bf3bb098eae` passes all 11 full modules, **204 cases/OS with zero failures or skips**. Both primary jobs 148461255110/148461256149 were read. Its managed-book backend equals the 3716 postimages already reviewed above; the additional current product change is only the dialog forwarding line.

[PR 3713 source run 48348743988](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48348743988) at `71a7b67e122415bf99e28e49d89b3e25cfa02bd2` passes **276 cases/OS**. Both actual primary jobs 148463044872/148463045523 show a strict XML gate rejecting missing/skipped/failed/error cases and requiring all six physical PCM publication cases. The tests use real WAV files and the existing shared publisher with controlled adapters; unchanged output publishes exactly, while changed output is refused without replacing original data or retaining a private stage.

The registered wrapper is **material to the accepted public Piper graph**: its qualifier registers a local profile, selects `local-<id>` voices and renders through `configured_voice_registry`. It can also be used by D03 registered-voice rendering. This review therefore carries the change through its explicit source proof rather than calling it unrelated. Adapter arguments, model input and binaries, profile/manifest/voice IDs, cache identity, engine admission, schemas and restored-activation rules are unchanged. The retained complete-graph managed-voice check uses unchanged `voices()` with no restored activation; zero-call replay and actual model results retain their original source IDs.

Of 22 named donor dependencies/test files, 21 whole blobs match receiver 6fa. The only difference is the already accepted Dordiai stream-cleanup update in `audio/engines.py`. I rechecked the entire module AST with only `DordiaiVoicesEngine` removed: it is identical, including Piper, `_wave_info`, `_output` and `synthesize_with_resources`. The existing 0e3 primary 104-case-per-OS bridge in 84049 continues to cover that class separately.

The accepted immutable 02e source/native result remains untouched. These bounded receiver changes provide compatibility for normal later composition; they do not postpone its acceptance, establish new model/voice quality or rights, or create another source/model/native gate. Final integration preserves all later receiver work and retains exact execution attributions.


No new test, model/native run, CI job, build, installation or product edit was performed for this review. Original native/model execution identities, prior failures, human/physical/quality limits and final common-election conditions remain unchanged.

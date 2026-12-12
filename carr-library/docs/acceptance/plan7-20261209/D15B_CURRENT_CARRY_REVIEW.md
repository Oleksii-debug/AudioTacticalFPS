# D15-B actual neural graph: scoped compatibility carry to e437

## Decision and exact source

**PASS — preserve the accepted D15-B complete neural-graph recovery scope at `e437951ec887fd50fd543606988a66bdeed4b7f0`.** The complete tree is `dcbf0376d9ef7a108354e01ed0a72b667b1b8845`; production source tree is `43d4a9dd103187c0d2f3ec552f8c220ee33a8e72`. No unexplained changed dependency remains in the executed ASR/OCR/Qwen/Piper recovery path.

This is a source-compatibility decision supported by existing primary execution receipts. It is not a new whole-graph execution at e437. It extends the earlier reviewed `c5259bf6` / `1b20227e` composition and retains the actual original execution identities. The review ran Git and Python syntax comparisons only: no product test, inference, provider request, native scenario, CI job or application installation was launched. Release-control state was not edited.

The associated read-only verifier, `verify_carry.py`, records every one of the **47 changed production paths** between 1b and e437 in `source-compatibility.json`, including exact before/after Git blobs and the applicability decision. It also checks the exact qualified donor groups and the limited upcoming engine B backup change. The original source reports are retained and hashed as inputs rather than silently replaced.

## Accepted actual evidence remains attached to its original executions

| Actual qualification | Successful Windows job | Successful Linux job | Scope retained |
| --- | --- | --- | --- |
| `15eec64754f3b0a5f9b1295986a5662608f8ea29`, [run 48312532018](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48312532018) | [148333192043](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48312532018/job/148333192043) | [148333192790](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48312532018/job/148333192790) | Four actual complete neural graphs per OS: library formats 1/2 × direct/protected restore; ten source contracts per OS. |
| `5ba87855fde0beb4f57022a94187fbc4b9e053d6`, [run 48313569002](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48313569002) | [148336850471](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48313569002/job/148336850471) | [148336849938](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48313569002/job/148336849938) | Same actual four-case scope plus explicit immutable ASR input/definition/completion/output inventories; 26 source contracts per OS. |

Both qualified sources have production tree `1e57b6401f52a38a05c2e0d157e79298666a5bbb`. The second run strengthens inspectable receipts without changing production/model protocols. Counts from the two runs are not pooled as additional distinct scenarios. Per run and per OS the four cases contain eight actual ASR inputs, 32 ASR exports, twelve actual Qwen completions and eight actual Piper synthesis calls. Actual OCR covers English and Ukrainian. The original independent reviews checked both OS archives, receipt identities, untruncated EOS completions, JUnit outcomes and the exact restored export oracle.

The retained invariants are: deliberate restore child exit 73; refusal to open the incomplete destination; recovery into a new root with the original detached; exact typed library/research/citation/import/job/audio data; exact retained ASR definitions and completion/output identities; completed OCR/ASR/translation/audio reuse without repeated OCR, ASR launches, provider calls or synthesis; absent transferred runtime/provider grants; and refusal to resume partially accepted or moved jobs without new authority. Audio uses explicit same-manifest readmission before cached output reuse.

The translation export remains a seven-file exact inventory. Six payload hashes stay identical. Only `translation-provenance.json` changes according to the already reviewed, receipt-derived `decoded_receipt_evidence` transition. Every other metadata value and JSON type remains bound to the exact expected canonical hash. This review introduces no normalization, wildcard or weakened integrity rule.

The original review files are `d15b-review-15eec647/REVIEW.md`, its `COMPOSITION_REVIEW.md`, and `d15b-review-5ba87855/REVIEW.md`. Their earlier failures, environment corrections and scope limits remain historical records. Public `faster_whisper` recovery evidence does not qualify the originally supplied private D07 worker. The actual translator is Qwen; this does not assert execution of a different translator or linguistic/acoustic quality.

## Exact unchanged persistence and authority boundaries

The verifier compares 1b directly to e437 and establishes:

| Boundary | Exact comparison | Recovery consequence |
| --- | --- | --- |
| Complete backup, sync and native metadata | **11 files byte-identical** | Existing manifest admission, immutable file handling, direct/protected restore, incomplete-root guards and metadata observations remain the accepted implementation. |
| ASR/transcription core | **13 files byte-identical** | Runtime admission, supervised execution, job definitions, saved completions, output inventory and historical restored verification are unchanged. |
| Translation service and persistence | **Seven files byte-identical** | Existing moved-root refusal, retained completion/export, checkpoint and derivative semantics are unchanged. |
| Assistant authority | `get`, `_load`, `review_instruction` and `submit` are AST-identical | Relocated assistant jobs still become attention/review-required before dispatch. Immutable reviewed plan admission remains intact. |
| Provider authority | Entire `BudgetLedger`, profile fingerprint, Qwen wire encoder and translation decoders are AST-identical | Existing request/profile binding, operation accounting and decoded translation identity are preserved. |
| Studio controller | Entire `ui/audio_studio.py` unchanged from 1b; entire `StudioController` also explicitly AST-compared | The exact graph’s script, save/open/recover/render and same-manifest re-admission route remains the same controller. |

The sole changed `transcription_subtitles.py` file changes reverse search from an unselected cue and strengthens publication of an explicitly edited subtitle project. The accepted graph retains the ASR worker’s native TXT/SRT/VTT/JSON completion outputs; it does not invoke that editor or edited-project exporter. `streamed_import_cli.py` changes a separate standalone CLI’s prepared-request reporting; the graph directly uses the unchanged `LibraryApp` and worker APIs.

## Material changes and their actual bridges

### OCR, import configuration and document fidelity

The new OCR/manual-rotation and HTML/MIME source is the accepted [#3651](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3651) source **`91561c004868f04670d5a513733b2faf7f6c28f8`**. This review independently read both primary jobs of [run 48317792938](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48317792938): Linux **148351791493**, Windows **148351792096**. Both logs bind their actual checkout to 91561c and complete **28 modules / 1,241 cases, zero failure or skip**. The parsed complete module inventories are retained in `ocr-primary-readback.json`.

The relevant executed groups include manual rotation source 38, actual native rotation 16, full/pending two-restore replay two, staged pinned-model readback eleven, automatic OCR persistence 32 and publication-configuration compatibility fourteen cases per OS. The two restore cases verify retained request/review/publication without repeated OCR. The accepted outcome and earlier prerequisite/fault-fixture failures are recorded in [the final PR acceptance comment](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3651#issuecomment-7553661791).

At e437, **68 files across the entire extraction, ingest and conversion subtrees are byte-identical to 91561c**. The sole remaining file, `extract/document_formats.py`, adds the five-line display-only `format_help_translations` accessor. Removing only that added function from an analysis AST makes the entire module equal to the qualified source. No import/publication implementation is silently assumed unchanged.

The actual D15-B OCR fixture uses explicit `Config(languages='eng')` or `'ukr'`, with automatic languages false, orientation false and default rotation zero. `config_dict` omits the new zero-rotation field, preserving the legacy JSON shape. The preset writer retains its previous schema when no nonzero rotation is selected; publication admission still accepts the released configuration shapes. The graph therefore does not enter the new rotated-raster or optional orientation/language-candidate branches.

Default native language inventory parsing is stricter, while the actual new runtime has completed both OS gates. Pinned model staging adds a post-close digest/size verification; it does not change model contents or selection. Existing source fingerprints correctly change for new extraction code. This is not permission to mix old unfinished extraction checkpoints with new runtime identities: normal admission remains authoritative.

Completed import replay is a separate, unchanged path. `ingest.worker._run_request` returns the retained completed result before resource admission or worker launch. Thus the new extraction fingerprint does not cause a completed restored OCR receipt to run OCR again. The queued TXT import in the complete graph continues through the unchanged ordinary application/worker APIs, with no HTML/MIME branch.

### Shared Piper render publication and replay

`audio/production.py` is materially changed from 1b: blob `27341cfa7d97989cdc44fa68b8bfea1851500713` becomes **`7b8f12be3ed49c539052a77381d7f2772fbfcf35`**. It binds decoded completion metadata to the same strict JSON bytes, rechecks original input/output digests through bounded final-content reads, and separates explicit pure Stop queries from arbitrary observers. These changes apply to the graph’s Studio render and cached replay, so an unchanged-source assertion would be incorrect.

The complete **80-file current audio subtree**, `ui/audio_studio.py`, `reader/narration_text.py`, `library_backup.py` and `native_file_metadata.py` are byte-identical to actual **`b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1`**. The independent current episode review supplies the actual Linux shared-render bridge at [run 48311528501 / job 148329665151](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528501/job/148329665151), artifact [16291531742](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528501/artifacts/16291531742), SHA256 `810d7b16f2fb350bc37d5ef7fd4295aa94c04d690ffdac41d4e2ff9ea6a7fe9d`.

That independently verified actual episode records 49 rendering calls plus three separate preparation calls. Cancel/resume/edit/take-A/take-B/replay/restore rendering-call counts are `[12, 36, 1, 0, 0, 0, 0]`. Replay and independent restore retain all final line events/hashes; 533 files and 972,133,945 bytes survive restore. The complete 23-file delivery was rehashed. This current bridge is explicitly Linux; it is not presented as a fresh Windows neural graph. The original actual Windows full-graph evidence remains attached to its own source.

The changed common content/cancellation implementation also has an exact **two-OS source gate**, independently consumed in this review: [run 48311528414](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528414), actual b240 checkout, Windows [148329665727](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528414/job/148329665727) and Linux [148329666495](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528414/job/148329666495). Each completes **32 modules / 1,145 source cases**, then **seventeen controlled proposal-loopback cases**, with zero failure or skip. This is existing evidence; no job was retriggered.

Those primary logs include snapshot-content authority 20, retained-asset review thirteen, output inventory 51, completed-output set 100, staged-output set 105, strict completion Stop 104, completion receipt 80 and render-dispatch cancellation 29 cases per OS. `audio-primary-readback.json` preserves all 33 module results and the exact checkout lines. These controls cover the material final-content/cancellation change on both platforms while the existing actual episode covers full synthesis/reuse/restore. They are not relabeled as model executions or added to the four-case graph count.

The old c525 report’s a26 attribution is being corrected separately: actual b240 is identified by the primary checkout, `source-commit.txt` and result receipt. The artifact name alone is not source authority. This review uses the actual b240 objects throughout.

### Providers, assistant search and other changed modules

Current `providers.py` and `provider_audio.py` are byte-identical to the independently accepted [#3680](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3680) source **`dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2`**, qualified in [run 48323630382](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323630382). The added typed audio-upload branch is selected only by `ProviderAudioRequest`; ordinary translation retains its prior default JSON content type, route, request fingerprint and approval/ledger checks. The graph’s Qwen wire encoder and translation decoders are AST-identical. The restored profile/ledger exclusions remain in the unchanged backup core.

The capability registry is declarative and supplies no implicit key read, discovery, network operation or execution grant. The full graph does not call it. New provider audio UI actions likewise are not executed in this graph; they retain their separate native acceptance.

The graph creates one explicit assistant `library.search` step. Changes in `AssistantService.run/_execute` add pure cancellation forwarding only for the built-in `audio.produce` adapter (and retain the canonical backup handling). The graph does not dispatch that audio adapter or use the LLM planner. Its restored-authority methods remain identical as recorded above.

The application/search changes are the accepted explicit-ranking route. All ten current relevant modules are byte-identical to **`029bc393ae125a23ed85641944806a6a310c1661`**, whose primary [run 48318080086 / Windows job 148352837438](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48318080086/job/148352837438) is independently reviewed in `D11_CURRENT_CARRY_REVIEW.md`: eight source modules / 453 cases plus native ranking/previous-reference checks. Default `diverse` leaves old cursor bindings intact; literal phrase search retains source order. The complete recovery graph uses that default literal path, with no semantic model or alternate ranking.

The remaining production paths are exhaustively classified in the verifier output. CSL changes add bounded numeric-string date admission without rewriting retained values; the graph does not invoke those new import cases. Legacy reading changes only translated historical descriptions. UI changes cover separate ordinary dialogs, labels and consent routes. Their presence does not alter complete-graph storage or justify a new native acceptance claim.

## Upcoming engine B: ordinary backup/restore only

The separately elected complete merge engine is [#3690](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3690), exact **`1a47d2d38c23003982c7fc0c133f09b9d01da48b`**. It is not yet asserted to be part of e437. This review checks only whether its `library_backup.py` change is compatible with ordinary old complete-graph fixtures lacking merge history. Full merge architecture and its native journey retain their separate review/qualification.

Current ordinary backup blob is `6282d4e60485bf6cded42b7fb50a0d9a6cee8516`; B’s is `b57efbb8dcafc77bbdb3b26a20d7d3e13fd618cc`. The exact delta adds one import and six inert-history hooks: path admission, empty-file allowance, inventory enumeration, create-time validation, manifest empty-file admission, and verification-time validation. **Removing only those seven additions in an analysis AST makes the entire B backup module identical to current e437.** No product source was modified to obtain this comparison.

`backup_merge_history` recognizes only `state/merge-history/<64-hex>/{manifest.json,files/<64-hex>}`. When that directory is absent, its archive enumeration returns an empty tuple. Its validation performs no data writes, creates no directories, restores no settings and invokes no jobs. Additional cancellation observations remain active. Old fixtures therefore gain no merge-history payload or executable authority, and continue through the same complete-backup/restore implementation.

When history does exist, the new producer checks a bounded, typed, content-addressed manifest and exact regular-file inventory/hashes. Its records remain inert and are not interpreted as live profiles, ledgers, notes, settings or jobs. That additional functionality is **not** inferred from the old neural graph, which has no merge-history fixture.

The separate independent [B source acceptance](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3690#issuecomment-7555465357) already records source run 48330397896 and 53 passing cases per OS with exact ZIP/source binding. That source result is preserved, without asserting a B native journey or a newly composed engine-B neural recovery execution. A future composition must retain the exact reviewed backup/history blobs or explicitly review its subsequent delta.

## Scope preserved and work not inferred

The actual four-case two-OS D15-B recovery evidence can carry to exact e437 through the unchanged persistence/authority implementation and the explicit OCR, shared-render and provider/ranking bridges above. **No additional model execution is required merely because the tree identifier changed.** The current review found no material executed graph dependency without explanation or existing qualification.

This conclusion preserves D15-B only. It does not mark the original whole Plan 7 complete, qualify a still-pending preferences/full-merge composition, substitute for ordinary native UI evidence, qualify the private ASR worker or a different translator, or claim acoustic/linguistic quality, human listening, physical power loss or installation. Any later candidate must retain these exact scopes and source relationships rather than treating this report as blanket acceptance of a moving branch.

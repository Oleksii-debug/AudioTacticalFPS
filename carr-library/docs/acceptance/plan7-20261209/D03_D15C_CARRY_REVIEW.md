# Plan 7: D03 manual episode and D15-C recovery carry to e437

**Decision: preserve the accepted D03 manual full-episode direction, `script_to_restored_scene` DONE route, and ordinary D15-C application-recovery scope at `e437951ec887fd50fd543606988a66bdeed4b7f0`.** The complete target tree is `dcbf0376d9ef7a108354e01ed0a72b667b1b8845`.

This conclusion follows explicit source comparisons and retained actual evidence. Two changed components are material: the shared audio publication/reuse guards and the Save All cancellation boundary. They are covered by the newer exact-source bridges below. They are not described as unchanged from c525/1b. Original execution commits remain attached to their own receipts; this is not a new whole-application run at e437.

The review read primary logs and downloaded the original artifacts, verified their published SHA256 values, compared Git source and Python syntax, and checked receipt contents. It ran no model, product test suite, native scenario, or provider call, and changed no release-control state.

## 1. D03 manual episode: preserved original acceptance plus the exact shared-render bridge

The original accepted manual Windows/Linux episode remains [run 48269487879](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48269487879), source `af0e103ed93f131aa3986f57c5efcac6f68b9872`, jobs 148183355076 and 148183355786, artifacts 16266398064 and 16266417221. It establishes eight chapters/48 lines, cancel after 12/resume 36, one edited line with 47 preserved, no new model calls for alternate takes/replay/restore, and 533 restored files on each OS. The earlier c525/1b acceptance correctly preserves that historical evidence.

From accepted carry `1b20227e29b4d243710d336604b2a25c0b0b7828` to e437, the manual route's application change is confined to `LibraryApp.search` and `search_page`: explicit ranking validation/options. All other `LibraryApp` methods are syntax-identical. The manual episode does not execute search.

The shared `audio/production.py` does change: blob `27341cfa7d97989cdc44fa68b8bfea1851500713` becomes `7b8f12be3ed49c539052a77381d7f2772fbfcf35`. The delta strengthens final input/output content checks, snapshots strict JSON bytes, separates pure cancellation queries from arbitrary observers, and rechecks completed render reuse/publication. These functions are used by manual Studio too. A blanket unchanged-source argument would be wrong.

There is an actual completed bridge: [run 48311528501 / job 148329665151](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528501/job/148329665151), **actual checkout `b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1`**. This existing Linux run uses public Piper for the complete episode after a local Qwen selected-script/manual-plan parity stage. The following common implementation is byte-identical between that executed b240 source and e437:

- The **entire 80-file `src/carr_library/audio` subtree**, including the exact changed production implementation, engines, jobs, content-cancellation helper, output measurement/publication, and project backup.
- The complete `ui/audio_studio.py`, not merely a selected method.
- `reader/narration_text.py`, `library_backup.py`, and `native_file_metadata.py`.
- `scripts/qualify_res03_full_episode.py` and `scripts/res03_import_probe.py`.

These support files, apart from the explicitly changed audio production implementation, also retain their prior 1b identities. Studio's file import and subsequent render/edit/backup operations remain the same existing manual implementation.

### Independently checked retained episode

Artifact [16291531742](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48311528501/artifacts/16291531742) is 40,951,380 bytes, SHA256 `810d7b16f2fb350bc37d5ef7fd4295aa94c04d690ffdac41d4e2ff9ea6a7fe9d`. The ZIP, exact source marker, product-tree marker, harness hash, result, stage receipts, and all 23 delivered files were independently verified.

| Actual stage | New rendering calls | Observed preservation |
| --- | ---: | --- |
| Cancel | 12 | Cancellation after two completed chapters |
| Resume | 36 | Completed eight-chapter/48-line episode |
| Text edit | 1 | Exactly one line's audio changes; 47 retain their hashes |
| Select take A | 0 | One intended line changes |
| Replace with take B | 0 | One intended line changes |
| Replay | 0 | Same completed line events and hashes |
| Independent restore | 0 | Same final line events/hashes; 533 files, 972,133,945 bytes |

The run records 49 rendering calls plus three separate preparation calls, 52 actual synthesis calls total. Its five strict source suites contain 269 passing cases and no failures/skips. All 11 actual phases pass. The final result is **5,721,021 frames at 24 kHz, 238.375875 seconds**; the earlier resume phase is **5,715,840 frames, 238.16 seconds**. Exact MP3 geometry is PASS. This review rehashed the delivered authored text, eight chapter WAVs, master WAV/MP3, four stems, timeline/captions, music artifacts, reading copy, dialogue excerpt, and completion receipt.

The new receipt is an actual Linux shared-render bridge; it is not a newly executed e437 Windows episode. The historical Windows manual evidence remains attached to af0. The scoped carry is supported by the exact common implementation and unchanged engine/Studio/backup dependencies, with the newer actual full-episode execution covering the changed publication/reuse path.

### Required erratum to the historical c525 carry document

The paragraph beginning “New directed evidence exists” in `plan7-c5259bf6-common-candidate-carry-20261209.md` misattributes the executed source to `a26a351ea3a523288015d045837b0ae4c1fb95a8`.

The independently reread primary log explicitly checks out b240, prints `HEAD is now at b240369`, and asserts that checkout against `EXPECTED_SOURCE`. Both `source-commit.txt` and `result.json.source_commit` contain full b240. The artifact name contains a26 because it uses the workflow's merge identity; that name is not the executed source.

- Correct actual source: `b240369e96c53d7437d2f0bb5fe87f21dcbf3ad1`.
- `product-tree.txt`: `edf72e4469c526b0e7a46650eae085a12d9424e8`, the **`carr-library` subtree**.
- Actual `carr-library/src` tree: `658e0c20eb4474a98892c38fb8c0f3e8a9f8272e`.
- Final geometry: 5,721,021 / 238.375875; retain 5,715,840 / 238.16 specifically as resume geometry.

The historical success remains valid. Comparisons previously labeled as an executed a26 comparison must be rebound to actual b240 before being used as runtime carry evidence. This review performed that b240 comparison directly. It does not infer completion of current D06 assistant/director behavior solely from the common audio subtree.

## 2. D15-C: newer complete bilingual application recovery

The newer original [run 48319750693](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319750693) executes exact `5fbb41d5aac4bacbb1e751aa767b1c801a9a23e1`. Both locales now complete all four real application processes in the same qualification source. Its three qualification files were received through #3677 / merge `647cbf3fc5b3228e31b1a2cb3bf8d0409c1e1775`. The current recovery probe is byte-identical to 5fbb.

| Locale | Native job | Artifact | Verified artifact SHA256 |
| --- | --- | --- | --- |
| EN | [148358716323](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319750693/job/148358716323) | 16293848121; 6,273,549 bytes | `b1738de9f515eedb5909e82a91e7db28f17401049b5f0db575809efb80fdfafe` |
| UK | [148358716245](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319750693/job/148358716245) | 16293158136; 6,293,235 bytes | `28217514a4069ad030d0b196e741301f19474c450f155140c0868695fa4fefb4` |

Each artifact independently verifies 456 source-contract cases with zero failures/errors/skips; all 288 distinct loaded product/bootstrap module hashes across the four children match exact 5fbb. Probe, observer, folder-observer, and retained diagnostic helper identities also match. Each parent's child-receipt hash and durable recheck match its original child receipt.

| Phase | EN PID / exit | UK PID / exit | Native checks per locale | Required speech assertions |
| --- | --- | --- | ---: | ---: |
| Save and deliberate abrupt exit | 4012 / 73 | 8048 / 73 | 27 | 1 |
| Recover draft and create backup | 984 / 0 | 2696 / 0 | 57 | 3 |
| Restore into another library | 4368 / 0 | 6276 / 0 | 128 | 2 |
| Reopen in another process | 7728 / 0 | 1404 / 0 | 91 | 2 |

After the deliberate exit, the saved note survives and a distinct pending draft remains recoverable. An explicit later save commits that draft and removes its checkpoint. The original source SHA256 remains `092bf2e5d2fd7eee57460a6ccf91bebb896c5c6b724961e4f7e39880d98ba532`. The original root is detached before restore. The original permission-record hash remains unchanged throughout each locale; relocated restore/reopen both explicitly refuse execution with the old permission. All five permission-UI predicates are true: original scope visible, original record unchanged, unapproved copy, Run disabled, current folders empty.

The corrected folder observer independently establishes all four actual selected addresses per locale through native address editing and UIA/MSAA shell values. It retains the bounded navigation gate. This supplies the missing actual-folder evidence from the older failed English attempt; that old failure remains recorded, not relabeled as passing.

Each locale supplies eight actual NVDA/eSpeak speech assertions bound to its exact phase product PID, nonzero focus HWND, transcript sequence/text, and the same `perf_counter_ns` capture interval. EN has 787 transcript records and UK 802. All eight phase WAV hashes and raw PCM hashes were independently recalculated; captures report actual WASAPI, nonzero samples, no capture errors, and closed owned resources. Owned NVDA exits 0 without forced termination in both locales.

## 3. Material Save All delta: exact newer source/native bridge

The Save All implementation changes after the older D15-C source. Its final reverse sweep now rechecks Stop for incomplete/no-write results and rechecks applicable legacy drafts without another write or unbounded retry. That material change is independently covered by [#3671](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3671), exact `4beecbb724542d18eb2e9020befbe3386892a363`, [run 48319297068 / job 148357113411](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319297068/job/148357113411).

Artifact 16293432734 is 125,702 bytes, verified SHA256 `3b6b7ba165122b1fc4418b2cfb5af40a0c26761f091e0ccc160c13ad2b429fb3`. Its 10 complete Save All source suites contain **179 passing cases**, zero failures/skips. Both EN and UK retain **98 native checks** for actual wx events/controls, Ctrl+S, File Save All, durable store writes, cross-draft edits, and deferred Close. Each locale's 290 loaded-module records comprise **279 Python-source hashes and 11 namespace-package paths**; all were checked against exact 4bee.

Current e437 is byte-identical to that qualification for `ui/save_all.py`, `ui/desktop_app.py`, `ui/reading_desk.py`, `ui/narration_editor.py`, the native Save All fixture, and every one of the 10 source-suite files. The Save All product blob is `0d67c4f8226f11effce089b5480b15a5083e72d2`; native fixture blob is `340f09853a35434bca1bf5e78c36573d6c6212e6`.

The new reverse-sweep Stop case is explicitly **SOURCE_REGRESSIONS_ONLY**. The unchanged native fixture does not establish that new specific boundary through native input. The Save All qualification also does not claim NVDA or physical keyboard execution; actual NVDA for ordinary application recovery belongs to the separate 5fbb qualification above.

## 4. Current recovery compatibility and restored permission UI

The entire `AssistantService._load`, `get`, `_report`, and `resume` syntax trees are identical at 5fbb, accepted carry 1b, and target e437. The original-library/permission refusal remains before restored execution. Between 1b and e437, the only changed service methods are `run` and `_execute`; they forward the pure content-cancellation query specifically to the built-in audio-production adapter. The ordinary completed one-source search/restore fixture does not execute that audio branch.

Other earlier assistant changes are already covered by the c525/1b carry and its existing source evidence; they are not silently reclassified as identical to 5fbb. The original library backup/restore, desktop lifecycle, note persistence, and recovery data remain the same implementations. The application adds explicit search ranking; the fixture uses the default literal mode, for which the new default `diverse` validation preserves the existing path and continuation identity. New academic CSL dates, document/OCR conversion, federated/thematic ranking, and provider/API modules do not execute in this single-TXT-note fixture.

The newer restored-permission captions and assistant Close/Escape registration are covered separately by [#3648](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3648), executed `035b8388a97401830b80c8d100ff157e2de32cd4`, [run 48318969529](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48318969529). Both primary logs were reread: EN job 148356335482 records 257 native observations, UK job 148356336401 records 255, both with no failures; each also passes its 24-case actual provider-cancellation/recovery companion. The separately accepted retained artifacts are EN 16293492636 and UK 16294565887.

The entire current `assistant_dialog.py` diff from that tested 035b implementation consists of passing the existing pure Stop predicate to `schedule_session.tick` and `service.resume`. Restored-job selection, original permission display, disabled Run, and Close behavior are otherwise unchanged. The successful native close used Tab/Space on Close; Escape is supported by the separate source lifecycle regressions, not promoted into an observed native Escape result.

## Carry decision and limits

The historical D03 and `script_to_restored_scene` entries should remain accepted/DONE, with this exact-target bridge appended and the b240 attribution erratum applied to the old report. Ordinary D15-C remains supported and now has the complete 5fbb bilingual four-process successor plus the explicit newer Save All and restored-permission UI bridges. The old c5 EN/3829 UK successes and the failed 3829 EN destination-selection attempt remain part of the evidence history.

No additional model or native rerun is indicated solely by this scoped carry. This does not claim a fresh e437 full episode or application recovery execution, D06 director completion, D15-B neural graph acceptance, physical power loss/hearing/keyboard acceptance, or a built/installed release. The other Plan 7 scopes retain their own required evidence.

Reproducible local checks: `verify_episode_saveall_carry.py` with `episode-saveall-verification.json`, and `verify_application_recovery_carry.py` with `application-recovery-verification.json`. Both completed PASS. The separate `PUBLISHED_CARRY_REVIEW.md` binds the shared provider/audio composition to the same e437 tree.

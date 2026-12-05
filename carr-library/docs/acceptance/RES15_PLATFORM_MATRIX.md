# RES-15 — єдина матриця приймання 18 напрямів

## Поточна авторитетна матриця — 05.12.2026, receiver e6c3704

База кожного рядка: `e6c37041b054f0f5fb390bd6d7188079e27a1cf4`. Попередній зріз `6a11adb3bf69590c8f004bfe1b4cafb80d71cf37` інтегровано #2384; докази збережено нижче. Попередній зріз 6a7e1ad інтегровано #2366; усі його докази залишаються історичними. Попередній зріз `4d5f81c42f11dd89ae7c7c233378b2887aba2d06` інтегровано #2351; його докази нижче історичні. Усі 18 фінальних напрямів OPEN. Єдина поточна таблиця нижче; решта — історичні докази. Не переносити PASS між SHA. Окремі product PR #2227 70fb, owner O995d і tested twin 2ea55027 не є receiver. Нові primary-log receipts наведено нижче; не стверджується, що весь receiver був повторно кваліфікований.

### Новий незалежний зріз — 05.12.2026, receiver e6c3704

- **DONE — exact #2379 primary document/citation and recovery qualification.** Checkout `be741873d6d0ed0ee0f5543ad98e31511a5ad46c`. [Document/citation 47547478761](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547478761), Linux 145759270179 and Windows 145759270388: 6 pytest receipts / 427 PASS each. [Recovery 47547478732](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547478732), Linux 145759270173 and Windows 145759270386: 22 receipts / 641 PASS each. All four jobs SUCCESS, no adverse reported. Command `python -X utf8 scripts/ci_check.py --jobs 2` with workflow selectors. Counts are executions, not a count of independent product capabilities.
- **DONE — actual mixed integrated failure preserved.** [Integrated 47547478768](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547478768), Linux job 145759270333: 63 pytest summaries / 2621 PASS; Windows job 145759270664: 262 summaries / 13674 PASS / 6 FAIL / 0 SKIP. Command `python -B scripts/ci_check.py --jobs 2` with step-specific selectors. Both failed steps: Translation and UI projection; Current restore admission and localized search. No release PASS, no forced merge of #2379.
- **DONE — isolate three translation lifecycle failures.** `tests/ui/test_translation_structure.py:275`, cancel-before-commit, resume-failure and inspection-failure all fail at `assert frame.working and entered.wait(3)` because frame.working is False before worker entry. No evidence that timeout is the cause. Remaining runtime/fixture diagnosis and actual correction OPEN. [Alert to product integrator](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7443015313).
- **DONE — reconcile three stale scan cursor tests without relaxing admission.** `tests/ingest/test_res10_scan_progress.py` expects pretty, UTF16 and reordered JSON aliases to be valid; current `src/carr_library/ingest/scan_pages.py:144` rejects noncanonical JSON before progress comparison. [PR #2386](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2386), exact test-only commit `5769ec09157fc6f69971ef9156ce2a68d70d88d4` from `4570628a820d3b9c100e063a1e164659a43b1065`: each existing parametrization now requires both direct and batch admission refusal plus canonical identical-position refusal. All 14 test cases retained. Production code unchanged. Target command `python -B scripts/ci_check.py --jobs 2 tests/ingest/test_res10_scan_progress.py`; new run NOT_RUN at review. Patch committed, not qualified.
- **DONE — receive RES07 snapshot correction status.** #2385 merged at `4570628a820d3b9c100e063a1e164659a43b1065`; donor #2382 `66606df16ed9d94d5c15219c30de81dade81484f` GitHub workflow metadata SUCCESS for [native diarization](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547675842), [DER oracle](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547675799), [source](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547675794). This review does not independently recount those primary logs; no new acoustic or receiver-wide qualification asserted.

### Новий незалежний зріз — 05.12.2026

- **DONE — fixture #2343 source qualification**. Exact CI twin `2ea55027b86180abbddbb7af48350b5e9e8d1b05`, [run 47535814299](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535814299), Windows job 145722833393 and Linux job 145722833905: each 98 distinct strict receipts / 3380 PASS / 0 FAIL / 0 SKIP, all exits 0; literal interruption 41/41 each. Command `python scripts/ci_check.py --jobs 2` with 98 explicit selectors; artifacts 15939558661 and 15939164011. PR head 4fb8625 and twin fixture blob 726fbb98f2f071e5b1d6362684d70b7f129d3a46 identical. Guard literal blob 755817f32210b85b10b4cbe9c7190935fa75029c identical on twin and receiver 5e823. Receiver still has old fixture 1c429f58; PR API mergeable=false when checked; no forced merge. [Updated PR receipt](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2343#issuecomment-7441274594).
- **DONE — exact integrated sibling source and convergence divergence**. Product `70fb26ae2cac8bca0a3583f19dc70c360cf1db37` [run 47538138911](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538138911), Windows 145730104427 and Linux 145730104202 each 101 modules / 3742 PASS / 0 FAIL/SKIP. Checkout exact SHA confirmed in primary log. However its literal.py blob 49e0dd2e29d77d0baaa2addb721fb15d2d810085 lacks Locator validation before candidate pruning; pagination.py 7f3bc976dd7a3d9e70640d1c7d9937e2f819eb28 lacks Locator call before reading. Receiver 5e823 has literal 755817f, pagination c302c61e64818a4a7fed7afbec0590dffd610ce8 and negative/positive tests 8dbfc58c00954fa65aed9e35988d78461ab61eee; candidate test_res11_search_locator.py absent (404). Candidate old fixture 1c429f58 passes its 41 cases without the guard; a source contract mismatch, not a newly executed negative test on 70fb. [Exact receiving instructions to existing integrator](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7441271379): preserve guard hunks + negative suite + corrected fixture, no blanket replacement. Candidate guard acceptance NOT_RUN.
- **DONE — exact 70fb durable import / draft / separate-root restoration** [run 47538138815](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538138815), Linux 145730100818 and Windows 145730101105, each 49 strict receipts / 1246 PASS / 0 FAIL/SKIP. Artifact IDs 15939799452 and 15941142588. No full installed owner claim.
- **DONE — exact 70fb bibliography and independent publication**. [Bibliography run 47538138762/job145730100312](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538138762/job/145730100312) Windows 27 strict modules / 1099 PASS / 0 FAIL/SKIP; [publication 47538138807/job145730100488](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538138807/job/145730100488) 13 source and 13 installed pytest PASS, separate EPUBCheck and offline DAISY workflow SUCCESS. No manual NVDA or real speech quality implication.
- **DONE — actual owner failure localized**. Exact `995dfdb74761146a0601be25c520ddd82dd0987b`, [run 47535188244/job145720912146](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535188244/job/145720912146), ordinary 259 modules / 9365 PASS / 1 FAIL / 0 SKIP, plus preceding independent 40 PASS native CMD routing (9405 executions total, not a 259-module total). Final-Stop branch of test_res06_artifact_receipts.py::test_bind_budget_and_digest_to_one_file_identity[overwrite-restored-mtime] failed at line 239, DID NOT RAISE PermissionError. Pre-open assertion passed. service.py 8f1ebf52e7ae6c969a81c28500525477249410e3 compares only metadata after last arbitrary callback; native timestamp coalescing is hypothesis, not measured. Existing RES06 owner has published successor 1deaebcf4b87436952ea50c0275c9925048d7f44; [integrator review](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7441116490) records remaining directory admission and CRT sharing-error concerns. New native source proof NOT_RUN in this audit; no competing fix, build or install. Owner assembly and transfer NOT_RUN on failed O995d.

### Новий незалежний зріз — 05.12.2026, receiver 6a11adb

- **DONE — current fixture receiving, not whole-product qualification.** Receiver 2396cd7 and original donor base 9279a02 have the identical stale test blob 1c429f58b40f493e12f773bfcc8a38191675b1ee. Current literal.py, pagination.py and test_res11_search_locator.py match the qualified twin 2ea55027 (755817f32210b85b10b4cbe9c7190935fa75029c, c302c61e64818a4a7fed7afbec0590dffd610ce8, 8dbfc58c00954fa65aed9e35988d78461ab61eee). Received exact previously qualified fixture blob 726fbb98f2f071e5b1d6362684d70b7f129d3a46 in [#2379](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2379), commit be741873d6d0ed0ee0f5543ad98e31511a5ad46c. GitHub compare confirms exactly one test file, +3/-1; no production change or removed regression. Three source runs queued: [document/citation 47547478761](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547478761), [integrated 47547478768](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547478768), [audio/recovery 47547478732](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47547478732). Current new candidate NOT_RUN when observed; GitHub mergeable false, no forced merge. Historical #2343 and 3380 PASS per OS not relabeled.
- **DONE — exact 70fb full local audio failure independently localized.** [Run 47538139029/job 145730101358](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538139029/job/145730101358) terminal at 17:22:05Z: 28,734 PASS, 4 FAIL, 211 SKIP, 34 subtests PASS, 6 warnings, 4749.13 s, exit 1. Four actual missed Windows mutation rejections: tests/assistant/test_res06_artifact_receipts.py:211 overwrite-restored-mtime (pre-open, distinct from O995d final-Stop); tests/audio/test_res03_retained_asset_review.py:97 earlier input mutated while later input hashed, :156 output-during-input-review; tests/audio/test_res04_stage_output_set.py:43 first_guard-overwrite-complete.json. Reader-native sibling skipped. Some skips explicitly lack mido, optional tensor or FluidSynth fixtures; no model/physical recording qualification inferred.
- **DONE — distinguish selected RES06 correction from residual three audio failures.** Direct compare 70fb→db37c4cf2f08225b1816f45d71a48ea87d556fa8 shows exactly four paths changed (assistant/service.py, its two tests and reader desk fixture); audio/production.py remains c33cc2825c7cdde6700fc22ef3ce28c4d299663d. Source locations :754 _verify_output_snapshots, :880 _publish_verified_output, :1291 _verify_render_assets rely on metadata freshness after releasing verified readers. Coalesced native timestamps are hypothesis, not measured. [Selected Windows control run 47546822244/job 145757193364](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47546822244/job/145757193364): original red 70 PASS/1 FAIL, green 130 PASS marker, separate Reader23 strict repeat PASS/0 FAIL/SKIP. This does not execute the three RES03/04 regressions. [Exact independent alert to existing integrator](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7442124374). Retain fault injections; do not fix via delays/relaxed assertions. Full corrected audio route NOT_RUN.
- **DONE — exact 70fb encrypted snapshots and installed native transfer.** [Run 47538138866/job 145730100901](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538138866/job/145730100901) SUCCESS: original source 648 PASS/15 deselected; repeated seven-module source and installed subsets each 233 PASS; separate isolated installed aggregate 393 PASS/15 explicit platform deselections, 408 collected, 0 adverse, 263.49s, 489 installed Python files checked. Actual native transfer receipt PASS; no manual NVDA or current final owner acceptance. Do not sum overlapping executions.
- **DONE — exact 70fb RES01 source scope.** [Run 47538138766](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47538138766), Linux job 145730100295: 2049 PASS; Windows job 145730100595: 2048 PASS/1 SKIP. Both exact checkout 70fb; skip not resolved in this review. Source suite, no new real voice inference or auditory assessment.

### Попередні незалежні докази та технічні виправлення

- **DONE — merged RES10 #2334**, exact donor `76563339a39a637e7a2d0844f47c878730836c2b`, [run 47530349646/job 145705888745](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47530349646/job/145705888745) SUCCESS. Independent primary log: 9 distinct strict receipts 3+20+9+1+250+18+10+8+33 = 352 PASS, 0 FAIL/SKIP, all exits 0. Existing `python -B scripts/ci_check.py --jobs 1` with nine selectors, actual process death/replay 48/96/192 corpus, 5000-file preflight. Compare all 5 changed blobs against merge 9279a02: 5/5 exact (workflow, runtime_identity.py, streamed_import_cli.py and two focused test files). Artifact 15936939591. Actual full 5000-file publication, installed Windows, actual NVDA and OCR model quality NOT_RUN.
- **DONE — merged #2309 regression identified, source test repair committed.** [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47529700054/job/145703909789) and [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47529700054/job/145703909996), exact `ab5f5d37fab4ad121b00d307dcd56c9868fdf900`, 98 modules, 3340 PASS / 40 FAIL / 0 SKIP each; 97 accepted, 1 rejected. All 40 failures originate in tests/search/test_res11_literal_control_signals.py: old synthetic source seed physical=0, ordinal=0; search/literal.py:271 calls Locator, anchors.py:21 rejects index <1. This is a stale test fixture; malformed-locator guards stay. [PR #2343](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2343), exact `4fb8625dcc5e12fdd20720f70f5c6b3488cca4bd` changes one test file, retains all 41 prior cases and adds exact physical/segment assertions after retry. CI twin `2ea55027b86180abbddbb7af48350b5e9e8d1b05` has the same root tree `4009834179dba2a51f0af5937389426726813b0a`; [existing strict full gate 47535814299](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535814299) IN_PROGRESS when checked. No PASS claimed; do not merge without evidence. Local git ls-remote failed DNS. Historical targeted #2309 126 PASS per OS (PR comment 7439486402), not a full pass.
- **DONE — real managed Windows A→B exact 0cc**, [run 47528112794/job 145699083003](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112794/job/145699083003) SUCCESS. Exact A `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`, B `0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba`. Source `scripts/ci_check.py --jobs 3`: 15 suites/433 PASS; installed `-I -B scripts/ci_check.py --installed --jobs 3`: 10 suites/241 PASS, all fail/skip/exit=0. Actual Inno setup, registry, vault, backup/restore, live-app exclusion, full-wrapper rollback, Repair, Uninstall, update, user source preservation all PASS in original JSON. 15 actual native migration criteria PASS, including public import/reference, inverse on actual health failure, committed V6 anchor, complete preserved original/catalog, refusal of inverse after new edition, and standard uninstall. Authenticode NOT_CLAIMED, production publisher NOT_CONFIGURED, NVDA NOT_RUN on this route. No new build/install initiated by RES15.
- **DONE — terminal original owner gate audit**, [run 47526141949/job 145693005138](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47526141949/job/145693005138) exact ec590: ordinary source 260 suites/9789 PASS, 45 SKIP, 0 assertion FAIL; 258 accepted, 2 rejected. Separate native CMD 40 PASS. 70 PASS/1 SKIP RES06 artifact receipts, 424 PASS/44 SKIP RES09 Argos installed evidence, both strict exit 1. Owner assembly and every subsequent installed/Setup/native/NVDA/delivery step skipped. This original run remains FAIL; not the earlier timeout. Successor [run 47535188244](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47535188244) O995d (source S64bbc) IN_PROGRESS. Direct readback of owner workflow lines 103/324 and binder CONFIG confirms complete Argos module excluded on Windows, including 424 portable tests, and no full_bundle_evidence module in source or installed ordinary selectors; owner comments already identify finite gaps [7439967190](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7439967190), [7440056003](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7440056003). Any green successor needs separate proof of those original coverage obligations before final acceptance; do not cancel another worker's active run.
- **DONE — actual integrated desktop evidence failure isolated**, exact 0cc [run 47528112753/job 145699083549](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112753/job/145699083549) FAILURE. Last 277-suite gate accepted 276; only test_full_bundle_evidence.py rejected with 1 FAIL +11 fixture ERROR (12 JUnit failures). Primary logs show stale test reading inline YAML at lines 36 and 171–173 after workflow extraction. Direct readback confirms production helper .github/scripts/carr_windows_full_bundle.ps1 contains actual final native build at 35, capture here-string at 71, invocation at 125, install at 155. Receiver 9279a02 still has original inline implementation, so do not import a candidate-only fixture fix blindly. Existing owners [7440267590](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7440267590) and [7440274115](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7440274115) are already correcting this seam. No duplicate fix. Exact corrected execution NOT_RUN at this audit.

### 18 напрямів — поточний receiver, докази окремих донорів

| № | Модуль / звичайний вхід | Поточна база | Критерій | Перевірений доказ (історичний донор / exact product) | Незакрита дія |
|---|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Дозволений референс, один профіль і різні мови, стабільна ідентичність | Історичні докази (не receiver PASS): OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS; реальний короткий en/uk OmniVoice CPU/AVX2 PASS; довга baseline CPU FAIL, окрема довга AVX2 PASS (точні донори вище/нижче); інтегрований RES-13 e08262c, 828 компонентних PASS у 14 модулях ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47397082209/job/145265371029)); інференс цього кандидата NOT_RUN Поточний інференс не виконано. Exact 0ccfb RES01 Windows 2048 PASS/1 SKIP, Linux 2049 PASS; no new model inference. Exact 70fb RES01 Windows 2048 PASS/1 SKIP, Linux 2049 PASS; no fresh inference. | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Точний текст, навігація, SAPI/Piper, вимова | Історичні докази (не receiver PASS): Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS; #2022 17 classifier startup + 55 ranking PASS; #2052 реальний Microsoft David Desktop en-US, 59988 PCM-кадрів/24 кГц, 32 native checks ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47375368491/job/145188913640)); окремий LangID probe FAIL через cp1252 stdout ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47387009811/job/145229918284)), результат класифікації не верифіковано Product a1a673d: 4 SAPI4 ABI PASS у незавершеному owner run; не реальний SAPI4 voice. Exact 1d6 source-native reader actual NVDA/eSpeak and non-silent render PASS; installed owner still pending. Exact 0cc RES02 cancelled after 35m; no original log/artifact available in owner report. Retry NOT_RUN. | OPEN — SAPI4 and broader SAPI5 qualification, language classifier real rerun, actual NVDA/listening |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Історичні докази (не receiver PASS): Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS; коротка двомовна сцена OmniVoice PASS, довга baseline CPU FAIL / AVX2 PASS; #2078 Windows production 32, integrity 10, chapter metadata 559, audio CLI 6, synthetic Studio 16 PASS Два chapter receiver runs із попереднього зрізу; новий be12c88 historical run 47524208057 (outcome not re-audited). Exact 0ccfb RES03 3013 PASS, 2/12 chapter selective rendering and resume PASS; installed publication 13 PASS. ec590 owner FAILED before assembly. Exact 70fb publication 13 source + 13 installed PASS; professional voice route NOT_RUN. Exact 70fb local audio failed on retained input and output publication (two cases); db37 retains identical production.py. Exact be74187 recovery 641 PASS per OS; synthetic source, not a complete studio acceptance. | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Запис, DSP, мікшер, LUFS/true peak | Історичні докази (не receiver PASS): Capture settlement 64, publication close 8 PASS; #2038 actual Piper Studio and native wx EN/UK PASS; #2066 native wx player suite 245 checks, includes pause/resume; actual device NOT_RUN Exact 70fb stage overwrite-complete.json missed rejection; corrected native output-set regression NOT_RUN. | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Локальна музика, MIDI/нейронні рушії, кеш | Історичні докази (не receiver PASS): MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Локальний типізований план, згода, спільні production services | Історичні докази (не receiver PASS): Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS; Qwen/Piper actual 858 source + 10 runtime stages at run 47280719729 Product a1a673d: Piper direct route FAIL, донор ad1f4b6; corrected product NOT_RUN. ec590 70 PASS/1 SKIP; successor native proof separate. O995d actual final-Stop stale digest FAIL; successor native proof still NOT_RUN in this audit. Exact 70fb pre-open overwrite-restored-mtime FAIL; selected db37 native control green130 incl Reader23; three RES03/04 failures remain outside that targeted gate. | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | ASR, таймкоди, WER/DER, мови та мовці | Історичні докази (не receiver PASS): Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained; numeric guard 26 PASS at #1853 exact donor; #2037 historical real NeMo short speaker missed (3/4), DER 22.790% full attention; independent quality OPEN Merged #2385 at 4570628 receives PCM snapshot integrity from #2382; three donor workflows reported SUCCESS; current complete inference NOT_RUN. | OPEN — acoustic WER/DER across materials, short/overlapping speakers and supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Відтворення, навігація кадрами, черга, конвертація | Історичні докази (не receiver PASS): Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS; #2066 exact 93bea28, Windows 4669 / 79 modules, Linux 1173 / 32; native 245 PASS including pause/resume, nine native receipts PASS ([run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47386338547)) | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | UA↔EN, терміни, оригінал, відновлення | Історичні докази (не receiver PASS): Loopback 19, observer/schema 224, wire response 48 PASS; #1974 222 literal + 21 local HTTP cases PASS per OS; exact donor b038ef0 ec590 Argos 424 PASS/44 SKIP; O995d excludes whole 468-case module from Windows, including portable 424. Exact be74187 Windows integrated job: three translation worker entry failures at test_translation_structure.py:275; corrective runtime qualification OPEN. | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Змішані документи, OCR, точні джерела | Історичні докази (не receiver PASS): Mixed corpus 1, TSV authority 13, gold metadata 37 PASS at merged d3acde0; separate #1845 exact OCR qualification: page coverage 42 PASS; native glyph FAIL persists; українська balanced 108/108 glyphs on pages, lines FAIL; словацька pages 84/108 (run 47282177601); #2078 Windows DOCX root 4 and text paths 10 PASS; mixed corpus 1 and EPUB import 13 PASS; #2076→#2089 exact EPUB extractor/navigation donor: 21 baseline FAIL / 101 PASS → 122 PASS, all three blobs identical on c7d0904 ([primary job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47388237689/job/145234275699)) Product a1a673d: RES-12 49 modules/1191 PASS per OS; не мовна якість OCR. Merged #2334 exact donor 76563339: 9 suites/352 PASS Linux, real process-death 48/96/192 and 5000-file preflight; 5/5 changed blobs identical on receiver 9279a02. Exact 70fb RES12 49/1246 each OS; no OCR model quality claim. Exact be74187 import/citation 427 PASS per OS; integrated scan alias 3 FAIL, test-only #2386 NOT_RUN. | OPEN — verified glyph-capable model and large corpus; fresh integrated EPUB suite |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Ізоляція, дублікати, масштаб і відновлення | Історичні докази (не receiver PASS): Retained assets 51, mixed corpus 1, gold metadata 37 PASS; #2078 mixed corpus 1, archive directory import 1, pending backup 62 PASS Product a1a673d: RES-11 101 modules/3721 PASS per OS; RES-12 49/1191 per OS. Merged #2334 250 journal and 33 pagination checks included in 352; full 5000-file publication NOT_RUN. Exact 70fb durable import/restore 49/1246 each OS; full 5000-file publication remains separate. Exact be74187 recovery 641 PASS per OS; scan admission contradiction #2386 remains open. | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Лексичний, семантичний, міжмовний пошук | Історичні докази (не receiver PASS): Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS; frozen exact-edition holdout 20 PASS at #1853 exact donor; #2078 academic workflow suites 6+4 and research workflow 5 PASS (source route, not native installed evidence) Product a1a673d: RES-11 101/3721 per OS; federated exact edition and search included. Exact 1d6 actual NVDA research smoke EN/UK 43 checks each PASS; separate donor. Merged #2309 full source FAIL both OS, 3340 PASS/40 FAIL/0 SKIP each. Old zero physical locator in native retry fixture corrected by #2343; exact-tree CI 47535814299 IN_PROGRESS. Exact #2343 twin 98/3380 each OS PASS; 70fb 101/3742 each OS but missing both Locator guards and negative suite; receiving action in #2227. Exact #2343 fixture received on current base in #2379, three new source runs queued; current PASS NOT_RUN. Exact #2379 integrated Windows FAIL despite document/citation 427 PASS per OS; do not merge on green sibling alone. | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Історичні докази (не receiver PASS): Gold metadata 37, revision snapshot 6, Word transport 29 PASS; #2078 printed label 20, finish label 17, saved evidence read bounds 8 PASS Product a1a673d: 27 strict bibliography modules/1099 PASS Windows plus native keyboard probes; RES-11 101/3721 per OS. Exact 1d6 native research and NVDA EN/UK PASS on synthetic source; real Word/Zotero still OPEN. #2309 focused 126 PASS per OS per original PR report; full FAIL retained. Exact 0cc native V5→V6 migration preserved catalog and original, 15 criteria PASS. Exact 70fb bibliography 27/1099 Windows PASS; Locator guards missing on 70fb, receiving action OPEN. Exact be74187 document/citation 427 PASS per OS, not actual installed Word/Zotero. | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Згода, ключі, бюджет, без повторного списання | Історичні докази (не receiver PASS): HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Save All, crash/ENOSPC, restore, без replay | Історичні докази (не receiver PASS): Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS on exact #1879 donor; #2078 SQLite transaction owners 12 + migration owners 18 per OS, project restore close 28 and pending backup 62 Windows PASS Product a1a673d: RES-12 49/1191 per OS, native Save All 98 checks per invocation; encrypted snapshot 218 source + 218 installed, native 44 checks. Exact 0ccfb: 233 source + 233 installed strict PASS; isolated full transfer collection FAIL, native successor NOT_RUN. Exact 0cc managed source 433 + installed 241 PASS; 15 native migration criteria, isolated transfer original FAIL retained. Exact 70fb 49/1246 each OS PASS; O995d final-Stop FAIL remains distinct. Exact 70fb encrypted snapshots SUCCESS; installed 393 PASS/15 platform deselections, 489-file byte check and native transfer PASS. Exact be74187 recovery 641 PASS per OS; no new native complete restore claim. | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Історичні докази (не receiver PASS): Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure; #1949 native UIA/MSAA names 100/100 each, NVDA NOT_RUN (run 47306706669); #2066 native wx 245 checks PASS, actual keyboard/NVDA NOT_RUN; RES-13 modal-lifetime 828 component PASS, physical UIA/MSAA/NVDA NOT_RUN Product a1a673d: native Save All and snapshot controls PASS; actual NVDA speech for full owner route NOT_RUN. Exact 1d6 automated actual NVDA/eSpeak reader and EN/UK research PASS (43 per locale); current 0ccfb independent installed EPUB/DAISY PASS. Not full owner or manual listening. Exact 70fb publication 13 source + 13 installed PASS; not NVDA. Exact db37 Reader23 strict source repeat PASS, not NVDA. | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | Підпис, SBOM, права, update/rollback | Історичні докази (не receiver PASS): Wheel license 507, update metadata 26, delivery admission 57 PASS; local TLS/TUF 24 PASS at #1853 exact donor; trust-file 44 PASS at #1850 exact donor; #2078 local TLS/TUF 24 PASS per OS; production signing/installed rollback NOT_RUN Product a1a673d: A-to-B and rollback PASS (prior section); production signature and full owner delivery still OPEN. ec590 owner qualification FAILED; 0ccfb sibling outcomes not inherited. 0cc actual A/B update/rollback/Repair/Uninstall PASS; Authenticode NOT_CLAIMED, publisher NOT_CONFIGURED. ec590 owner FAIL, 0cc integrated source FAIL, O995d owner IN_PROGRESS with coverage gaps. O995d owner terminal FAIL at 259 source modules, assembly/transfer NOT_RUN; do not promote sibling PASS. Exact 70fb full local audio FAIL; db37 targeted integrity/reader gate is not full release. Exact #2379 Windows integrated 13674 PASS / 6 FAIL / 0 SKIP; Linux independent 2621 PASS, no release verdict. | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | `e6c37041b054f0f5fb390bd6d7188079e27a1cf4` | 135 catalog identities, declaration separate from execution | Історичні докази (не receiver PASS): Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

### Мовний каталог — декларація та виконання окремо

| Можливість | Заявлена | Виконана перевірка / межа |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Native controls Save All and encrypted snapshot at a1a673d PASS; actual NVDA/eSpeak source reader and research EN/UK PASS on 1d6; installed full route NOT_RUN |
| TTS | Лише встановлений рушій і доступні голоси | SAPI4 ABI 4 PASS a1a673d, actual SAPI4 voice NOT_RUN; historical SAPI5/Piper outputs retained; Piper direct-route FAIL |
| Клонування | Один дозволений референс у мовах рушія | Historical OmniVoice short EN/UK inference, no new inference |
| Вимова | Engine/dictionary-specific | Historical normalization/stress tests, no new acoustic evaluation |
| OCR | Мови встановлених моделей | Import and restoration source cohort, not OCR quality; historical glyph failures retained; #2334 import identity and crash source tests, not recognition quality |
| ASR | Мови встановленого рушія | Historical ASR/DER evidence retained, no new model quality run |
| Переклад | Локальний рушій і мовна пара | Receiver changed probes/fixtures; Argos complete module omitted in O995d Windows route; real linguistic evaluation NOT_RUN |
| Пошук | Лексичний та локальний семантичний | RES-11 exact a1a673d source retrieval, 101 modules/3721 PASS per OS; new #2309 40 FAIL each OS, #2343 exact-tree strict CI 3380 PASS each OS; 70fb guard-negative suite absent; independent language relevance NOT_RUN |

### Наскрізні маршрути

- Документ → бібліотека → пошук → цитата: #2334 реальне переривання та відновлення імпорту, #2309 full source FAIL у старій фікстурі повторного пошуку; #2343 CI PASS, but 70fb has missing Locator guards and negative suite; 70fb RES12 and bibliography PASS remain separate. Exact 0cc реальний A/B імпорт і бібліографічна міграція; попереднє 1d6 NVDA EN/UK. Один фінальний встановлений маршрут із точною цитатою NOT_RUN.
- Сценарій → голоси → дублі → сцена → експорт → відновлення: 0cc synthetic chapters 2/12 і вибірковий рендер PASS; 0cc managed restore PASS, isolated sync transfer FAIL; реальний повний ручний локальний сценарій із дозволеним голосом, оцінкою якості та остаточним відновленням NOT_RUN.

Під час цього циклу незалежно прочитано первинні журнали, перевірено exact blobs і повідомлено інтегратора про missing guard; нової компіляції, інсталяції або локального тесту не запускали (git ls-remote DNS error). Попередній тестовий патч тепер має завершену source-кваліфікацію. Main і канонічну carr-library не змінено. Наступні незалежні дії: прийняти #2343 разом із двома Locator guards і negative suite без втрати candidate changes; завершити existing final-Stop successor і owner/consumer; виконати реальні моделі, NVDA, listening, signature/rights і наскрізні маршрути.

---

## Історія — попередній зріз #2329, не поточна матриця

## Історична матриця — 05.12.2026, receiver 1134357

Базовий SHA кожного рядка — `1134357f693ee41fab87cbbbd32fa263989181b8`. Від попереднього receiver be12c88eda2f9486cfd28d9c9aa2ba0792858238 — 13 комітів, 8 змінених шляхів (OmniVoice, library backup, runtime settings, media CI та їх тести); матриця base blob незмінна. Усі 18 фінальних напрямів OPEN. Єдина поточна таблиця нижче; решта документа — історія доказів. Поточний product PR #2227: `0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba`, product tree `c5ff864cb66ecbca109ff4d5694150b5584a5e07` за PR; canonical owner producer `ec5903c2f8613d1c1b4c3f55ad05784ec645731f` — окрема ідентичність, а не receiver.

### Нові незалежно перевірені первинні докази — наступний зріз

- **DONE — source-native NVDA** [run 47524579786/job 145688068608](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47524579786/job/145688068608), exact `1d6a9190f1b7dcbbec0b37fec18b8b9c6046e6c8`, SUCCESS. Real portable NVDA/eSpeak generated speech in focused reader and Search Center, native key and UIA/MSAA providers, EN and UK research smoke 43 checks each (actual JSON PASS / failures=[]); actual recorded render gate required nonzero samples/packets, source mode required application uninstalled. Commands: `python -I -B -X utf8 scripts/windows_nvda_reader_smoke.py --nvda-receipt ... --source-commit ... --mode source --require-uninstalled --report ...`; `python -I -B -X utf8 tests/ui/native_nvda_research_smoke.py --nvda-root ... --output ... --ui-language en|uk --source . --speech-output espeak --owned-source-receipt ... --source-commit ...`. Three owned audio captures passed workflow constraints; capture endpoint speaker/process identity NOT_ESTABLISHED; generated speech logs not subjective listening, not all controls or installed owner NVDA. Logged NVDA transient focus/handle errors remain visible; final smoke checks passed.
- **DONE — exact current RES-03** [run 47528112880/job 145699083277](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112880/job/145699083277), `0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba`: independently summed 19 actual pytest summaries, 3013 PASS (no skipped/failures reported). Current publication boundary 28 PASS, source types 8 PASS. Original ec590 workflow failed obsolete exact-20 assertion; corrected sibling succeeded. `python -m pytest -q tests/audio/test_res03_publication_verify_boundary.py --junitxml=res03-source-results/publication-verify-boundary.xml`; `python docs/reference/kx47/studio-fixture/verify_selective_render.py "$root" "$CARR_FFMPEG" "$EXPECTED_SOURCE_SHA"` and `verify_long_queue.py` with same arguments: 2 chapters/34,107 frames and 12 chapters/24 lines/162,881 frames, 12 avoided synthesis requests on long resume, exact PCM dialogue export. Synthetic speech only; professional voice/listening/native keyboard/NVDA NOT_RUN in this route.
- **DONE — independent installed publishing** [run 47528112747/job 145699082761](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112747/job/145699082761), exact 0ccfb: source 13 PASS and installed 13 PASS for test_publication_acceptance.py, no adverse cases. Verified installed 489 declared Python files. Independent EPUBCheck 5.3 and offline DAISY DTD gates PASS (actual scripts, not declared format support). Wheel SHA256 `2e2c32135decd3e217a4b078e7d687021937f68dbe20cf8a66b0c086768a0f6d`. Command `python -I -B scripts/daisy_schema_acceptance.py --schemas ... --require-installed --report ...` and workflow source/installed regression commands. Not final owner wheel identity or audio quality.
- **DONE — exact current RES-01 source cohort** [Windows job 145699082966](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112884/job/145699082966) 2048 PASS / 1 SKIP; [Linux job 145699083249](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112884/job/145699083249) 2049 PASS / 0 SKIP; both exact 0ccfb, workflow SUCCESS. Actual physical PCM tests: 64 stem reconstruction, 15 listening-copy, 14 embedded chapters, 27 pre-master stems, 2 render receipt checks on each, included in counts. Keep Windows skip visible; skip reason not independently established in this audit. Actual neural voice inference/listening NOT_RUN in this cohort.
- **FAIL — exact current encrypted snapshot sibling** [run 47528112847/job 145699083219](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47528112847/job/145699083219), exact 0ccfb. Seven strict suites each in source and installed mode, 233 PASS per mode / 0 FAIL/SKIP, then `python -I scripts/installed_sync_probe.py` exits 1 at collection: tests/sync/test_media_cancellation.py:12 imports tests.storage.test_incremental_media_cancellation and tests.ui.test_portable_sync; ModuleNotFoundError: No module named 'tests'. 15 policy deselections; no passing transfer suite inferred. Script blob `e2c4a6650a32719e63afd5e1e1f4e63089afca0d` identical on receiver and candidate, copies sync tree plus three helper files but omits package markers and two new helper modules. Candidate contains tests/__init__.py and tests/storage/__init__.py; receiver does not yet have test_media_cancellation.py. Isolated `-I` and no test root import authority in command; use staged test-only root, preserve installed identity and full collection. Existing [integration-owner correction claim](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7439431835) is exact overlapping scope; no duplicate implementation or unchanged rerun. Actual current native transfer stage NOT_RUN after failure. Correction NOT_RUN in this audit.
- **IN_PROGRESS — canonical owner** [run 47526141949/job 145693005138](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47526141949/job/145693005138): exact ec590, source binding and native CMD routing SUCCESS, source contract stage active at query. Subsequent owner assembly, sealed Setup.cmd, installed NVDA and ZIP not yet qualified. Retain all earlier failures at their own revisions; do not treat 0ccfb sibling pass as canonical owner PASS.

### Попередні первинні докази (точні історичні донори)

- **DONE — RES-11 search/citation source cohort, exact product a1a673d.** [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214841/job/145637252978), [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214841/job/145637253240): кожен 101 унікальна JUnit module receipt, 3721 PASS, 0 FAIL/SKIP/nonzero pytest exit. Команда `python scripts/ci_check.py --jobs 2` з workflow selectors. У межах cohort: exact edition 17, federated 90, paged CLI 10, advanced research E2E 10, Word transport 29, academic library 107, search panel accessibility 58. Це source coverage обох ОС, не реальна Word інтеграція, не NVDA.
- **DONE — bibliography and import Windows qualification, exact product a1a673d.** [Job 145637252556](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214722/job/145637252556): 27 distinct strict receipts / 1099 PASS, 0 FAIL/SKIP/nonzero pytest exit; `& $env:CARR_PYTHON scripts/ci_check.py --jobs 3 @suites`. Native Tab and Shift+Tab between citation style and scope confirmed by actual log. Academic document export 10, bibliography workbench 39, CSL 79, custom CSL 132, import replay 24. No blanket installed release verdict.
- **DONE — RES-12 import/drafts/restore exact product a1a673d.** [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214912/job/145637253262), [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214912/job/145637253540): 49 distinct JUnit receipts / 1191 PASS on each, 0 FAIL/SKIP/nonzero pytest exit; three `python scripts/ci_check.py --jobs 2` groups. Windows two native Save All JSON receipts, each 98 checks, include held note transaction, deferred Close, durable writes, failed note remaining editable, normal close unregister. These are native event checks, not NVDA speech. Separate-root restore included; not all physical crash/ENOSPC scenarios.
- **DONE — encrypted snapshot and installed transfer exact product a1a673d.** [Windows job 145637252598](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214743/job/145637252598): seven strict source files 218 PASS and same seven installed files 218 PASS, no FAIL/SKIP; `python scripts/ci_check.py --jobs 3 ...`, `python -I -B scripts/ci_check.py --installed --jobs 3 ...`. Separate `python -I scripts/installed_sync_probe.py`: 383 PASS, 15 explicitly deselected of 398, 0 FAIL/SKIP; installed module in site-packages. `python -I tests/ui/probe_portable_sync_native.py --native --encrypted`: 44 checks PASS, actual Library menu, native masked password, transfer receipt, trust-code nonautofill. Do not sum overlapping case sets or treat native GUI checks as NVDA.
- **FAIL retained — owner release, exact product a1a673d.** [Job 145637243114](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508211384/job/145637243114) original log independently audited: 147 completed strict JUnit receipts across earlier stages (145 distinct paths; 4777 passing executions, overlapping modules, 0 FAIL/SKIP in completed receipts). Outer step Qualify SAPI voice identity against real prepared Windows audio timed out at six minutes (10:43:54 UTC); final four reported modules 33/43/18/7 PASS, native SAPI4 ABI 4 PASS earlier. This does not certify the truncated stage or real SAPI4 voice. Retain prior timeout and Piper FAIL, neither is closed by the new subset results. Owner workflow subsequent full acceptance NOT_RUN. New receiver chapter run [47524208057](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47524208057) IN_PROGRESS when queried.

| № | Модуль / звичайний вхід | Поточна база | Критерій | Перевірений доказ (історичний донор / exact product) | Незакрита дія |
|---|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Дозволений референс, один профіль і різні мови, стабільна ідентичність | Історичні докази (не receiver PASS): OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS; реальний короткий en/uk OmniVoice CPU/AVX2 PASS; довга baseline CPU FAIL, окрема довга AVX2 PASS (точні донори вище/нижче); інтегрований RES-13 e08262c, 828 компонентних PASS у 14 модулях ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47397082209/job/145265371029)); інференс цього кандидата NOT_RUN Поточний інференс не виконано. Exact 0ccfb RES01 Windows 2048 PASS/1 SKIP, Linux 2049 PASS; no new model inference. | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Точний текст, навігація, SAPI/Piper, вимова | Історичні докази (не receiver PASS): Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS; #2022 17 classifier startup + 55 ranking PASS; #2052 реальний Microsoft David Desktop en-US, 59988 PCM-кадрів/24 кГц, 32 native checks ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47375368491/job/145188913640)); окремий LangID probe FAIL через cp1252 stdout ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47387009811/job/145229918284)), результат класифікації не верифіковано Product a1a673d: 4 SAPI4 ABI PASS у незавершеному owner run; не реальний SAPI4 voice. Exact 1d6 source-native reader actual NVDA/eSpeak and non-silent render PASS; installed owner still pending. | OPEN — SAPI4 and broader SAPI5 qualification, language classifier real rerun, actual NVDA/listening |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Історичні докази (не receiver PASS): Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS; коротка двомовна сцена OmniVoice PASS, довга baseline CPU FAIL / AVX2 PASS; #2078 Windows production 32, integrity 10, chapter metadata 559, audio CLI 6, synthetic Studio 16 PASS Два chapter receiver runs із попереднього зрізу; новий be12c88 run 47524208057 IN_PROGRESS. Exact 0ccfb RES03 3013 PASS, 2/12 chapter selective rendering and resume PASS; installed publication 13 PASS. | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Запис, DSP, мікшер, LUFS/true peak | Історичні докази (не receiver PASS): Capture settlement 64, publication close 8 PASS; #2038 actual Piper Studio and native wx EN/UK PASS; #2066 native wx player suite 245 checks, includes pause/resume; actual device NOT_RUN | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Локальна музика, MIDI/нейронні рушії, кеш | Історичні докази (не receiver PASS): MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Локальний типізований план, згода, спільні production services | Історичні докази (не receiver PASS): Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS; Qwen/Piper actual 858 source + 10 runtime stages at run 47280719729 Product a1a673d: Piper direct route FAIL, донор ad1f4b6; corrected product NOT_RUN. | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | ASR, таймкоди, WER/DER, мови та мовці | Історичні докази (не receiver PASS): Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained; numeric guard 26 PASS at #1853 exact donor; #2037 historical real NeMo short speaker missed (3/4), DER 22.790% full attention; independent quality OPEN | OPEN — acoustic WER/DER across materials, short/overlapping speakers and supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Відтворення, навігація кадрами, черга, конвертація | Історичні докази (не receiver PASS): Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS; #2066 exact 93bea28, Windows 4669 / 79 modules, Linux 1173 / 32; native 245 PASS including pause/resume, nine native receipts PASS ([run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47386338547)) | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | UA↔EN, терміни, оригінал, відновлення | Історичні докази (не receiver PASS): Loopback 19, observer/schema 224, wire response 48 PASS; #1974 222 literal + 21 local HTTP cases PASS per OS; exact donor b038ef0 | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Змішані документи, OCR, точні джерела | Історичні докази (не receiver PASS): Mixed corpus 1, TSV authority 13, gold metadata 37 PASS at merged d3acde0; separate #1845 exact OCR qualification: page coverage 42 PASS; native glyph FAIL persists; українська balanced 108/108 glyphs on pages, lines FAIL; словацька pages 84/108 (run 47282177601); #2078 Windows DOCX root 4 and text paths 10 PASS; mixed corpus 1 and EPUB import 13 PASS; #2076→#2089 exact EPUB extractor/navigation donor: 21 baseline FAIL / 101 PASS → 122 PASS, all three blobs identical on c7d0904 ([primary job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47388237689/job/145234275699)) Product a1a673d: RES-12 49 modules/1191 PASS per OS; не мовна якість OCR. | OPEN — verified glyph-capable model and large corpus; fresh integrated EPUB suite |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Ізоляція, дублікати, масштаб і відновлення | Історичні докази (не receiver PASS): Retained assets 51, mixed corpus 1, gold metadata 37 PASS; #2078 mixed corpus 1, archive directory import 1, pending backup 62 PASS Product a1a673d: RES-11 101 modules/3721 PASS per OS; RES-12 49/1191 per OS. | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Лексичний, семантичний, міжмовний пошук | Історичні докази (не receiver PASS): Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS; frozen exact-edition holdout 20 PASS at #1853 exact donor; #2078 academic workflow suites 6+4 and research workflow 5 PASS (source route, not native installed evidence) Product a1a673d: RES-11 101/3721 per OS; federated exact edition and search included. Exact 1d6 actual NVDA research smoke EN/UK 43 checks each PASS; separate donor. | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Історичні докази (не receiver PASS): Gold metadata 37, revision snapshot 6, Word transport 29 PASS; #2078 printed label 20, finish label 17, saved evidence read bounds 8 PASS Product a1a673d: 27 strict bibliography modules/1099 PASS Windows plus native keyboard probes; RES-11 101/3721 per OS. Exact 1d6 native research and NVDA EN/UK PASS on synthetic source; real Word/Zotero still OPEN. | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Згода, ключі, бюджет, без повторного списання | Історичні докази (не receiver PASS): HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Save All, crash/ENOSPC, restore, без replay | Історичні докази (не receiver PASS): Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS on exact #1879 donor; #2078 SQLite transaction owners 12 + migration owners 18 per OS, project restore close 28 and pending backup 62 Windows PASS Product a1a673d: RES-12 49/1191 per OS, native Save All 98 checks per invocation; encrypted snapshot 218 source + 218 installed, native 44 checks. Exact 0ccfb: 233 source + 233 installed strict PASS; isolated full transfer collection FAIL, native successor NOT_RUN. | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Історичні докази (не receiver PASS): Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure; #1949 native UIA/MSAA names 100/100 each, NVDA NOT_RUN (run 47306706669); #2066 native wx 245 checks PASS, actual keyboard/NVDA NOT_RUN; RES-13 modal-lifetime 828 component PASS, physical UIA/MSAA/NVDA NOT_RUN Product a1a673d: native Save All and snapshot controls PASS; actual NVDA speech for full owner route NOT_RUN. Exact 1d6 automated actual NVDA/eSpeak reader and EN/UK research PASS (43 per locale); current 0ccfb independent installed EPUB/DAISY PASS. Not full owner or manual listening. | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | Підпис, SBOM, права, update/rollback | Історичні докази (не receiver PASS): Wheel license 507, update metadata 26, delivery admission 57 PASS; local TLS/TUF 24 PASS at #1853 exact donor; trust-file 44 PASS at #1850 exact donor; #2078 local TLS/TUF 24 PASS per OS; production signing/installed rollback NOT_RUN Product a1a673d: A-to-B and rollback PASS (prior section); production signature and full owner delivery still OPEN. ec590 owner qualification in progress; 0ccfb sibling outcomes not inherited. | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | `1134357f693ee41fab87cbbbd32fa263989181b8` | 135 catalog identities, declaration separate from execution | Історичні докази (не receiver PASS): Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

### Мовний каталог — декларація та виконання окремо

| Можливість | Заявлена | Виконана перевірка / межа |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Native controls Save All and encrypted snapshot at a1a673d PASS; actual NVDA/eSpeak source reader and research EN/UK PASS on 1d6; installed full route NOT_RUN |
| TTS | Лише встановлений рушій і доступні голоси | SAPI4 ABI 4 PASS a1a673d, actual SAPI4 voice NOT_RUN; historical SAPI5/Piper outputs retained; Piper direct-route FAIL |
| Клонування | Один дозволений референс у мовах рушія | Historical OmniVoice short EN/UK inference, no new inference |
| Вимова | Engine/dictionary-specific | Historical normalization/stress tests, no new acoustic evaluation |
| OCR | Мови встановлених моделей | Import and restoration source cohort, not OCR quality; historical glyph failures retained |
| ASR | Мови встановленого рушія | Historical ASR/DER evidence retained, no new model quality run |
| Переклад | Локальний рушій і мовна пара | Receiver changed probes/fixtures; current real linguistic evaluation NOT_RUN |
| Пошук | Лексичний та локальний семантичний | RES-11 exact a1a673d source retrieval, 101 modules/3721 PASS per OS; independent language relevance NOT_RUN |

### Наскрізні маршрути

- Документ → бібліотека → пошук → цитата: new exact product RES-11 / bibliography / RES-12 evidence above; separate source and native components PASS. 1d6 source actual NVDA research EN/UK PASS; one complete installed native workflow on final composed source with exact original citation remains NOT_RUN.
- Сценарій → голоси → дублі → сцена → експорт → відновлення: prior two chapter cohorts + encrypted snapshot and native Save All proof; Piper route FAIL on exact product; 0ccfb synthetic 2/12 chapter routes PASS, isolated installed transfer collection FAIL; combined manual local real-reference and listening/restore final run NOT_RUN.

Немає нового source code, compilation, install or test launch in this evidence audit; historical CI raw receipts were read, not rerun. Main and canonical unchanged. Next: integration owner closes exact transfer fixture closure; finish ec590 owner run and original-wheel consumer without relabelling; actual models/listening/full installed NVDA/signature/rights.

---

## Історія попередніх зрізів — не поточна матриця

## Поточний контрольний зріз — 05.12.2026 (після #2286)

Робочий receiver `0f97fbcc4b64aba95c1715cda128891276b86584`. Усі 18 фінальних напрямів OPEN; попередній зріз і всі попередні донорські докази з #2182 збережені нижче. Нові результати НЕ переносяться на цей receiver без власного виконання чи exact-tree proof.

- **DONE — незалежна локалізація другого блокера #2227.** На product head `a1a673d165efe63bc2c8995de2f4bc0398bb985e`, [Windows integrated job 145637252708](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214711/job/145637252708), 138 унікальних JSON assistant receipts: 6843 PASS, 1 FAIL, 0 SKIP; exit 1. Єдина невдача: `tests/assistant/test_res06_local_director_piper.py::test_direct_route_executes_only_after_review_and_replays_receipt` (93/94 PASS у файлі); `scripts/qualify_local_director_piper.py:171,373`, ValueError про точний голос, мову чи порядок тексту. Це окремо від шестихвилинного timeout owner job. Після FAIL source gate наступне повне integrated source, bundle та native installer у цьому job NOT_RUN. Окремі native keyboard/recovery і Linux jobs у цьому workflow SUCCESS, не весь Windows gate.
- **DONE — звірка придатності вже готового виправлення.** [Донор ad1f4b6](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/ad1f4b6afc9219d686e6974821a1b3609c811f9f) додає явний ObservedRegistry.synthesize_admitted, передає чинний lease через synthesize_with_resources і реєструє тільки успішний фактичний виклик; не послаблює контроль порядку, тексту чи голосу. Два старі product blobs `0eb8870fec4163b0a4e50228afb8fe3e1822d427` і `1e246c096ec086d00d65513d74baaf26f70edd5f`; два донорські `d348a5878bac3acd20c3f99b35c6ad3c9b917ed2` і `fb5f750b5bce105b2ff23d4695aabe86b498cba1`. Product і donor engines.py blob однаковий `b8be804f1654580fd434c90bee715fd452596519`. Receiver 27cd9f47 engines.py `4b98da80eb43d703bd3babc38ff8fe3aea28ccd9` не має обох admitted API: просте перенесення двох файлів на cloud-handoff некоректне. [Передано інтегратору #2227](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7437936131). Донорські 98 PASS зареєстровані [окремо](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/4cc70ab5f08535e29d082474fd4d7c9099c5cae5/carr-library/docs/acceptance/piper-admitted-observation-20261205); повтор Windows product NOT_RUN.
- **DONE — фактичний Windows A-to-B і міграція на exact product a1a673d.** [Run 47508214705/job 145637252565](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508214705/job/145637252565), primary JSON: actual Inno, backup restore, Windows registration, vault, live-app exclusion, full-wrapper rollback, Repair, Uninstall, update, user source preserved PASS. A `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`; setup A SHA256 `e634f9a499499af2ae08747ba03baea5ea20aaef9cf176f9d24c92f0708d398d`; setup B SHA256 `63c66fc99a76c0c1d6c7602e3f9db922dc1f2b641fce1a33a44e74cdb1e7cfd9`. Actual V5→V6 native migration 15 checks PASS; complete original/catalog preserved, 26 tables/21 rows; inverse on controlled health failure, new edition refusal without data loss and committed recovery PASS. Two source gate selections 15/15 and 10/10 modules; overlaps not summed. Command in original log: `scripts/windows_managed_academic_migration_smoke.py --setup-a ... --build-a ... --prepared-b ... --source-a ... --source-b ... --source-a-repository ... --work ... --report ...`. Authenticode NOT_CLAIMED, production publisher NOT_CONFIGURED, NVDA NOT_RUN, normal installed GUI separate; no claim of signed public update. This is donor evidence for directions 10/11/12/14, not current full product acceptance.
- **DONE — два окремі receiver chapter source runs.** [4288d9a5 / 47513636242](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47513636242/job/145654255473) і [91690d0 / 47519020805](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47519020805/job/145670953618) SUCCESS; original JSON binds the exact source SHA separately. На кожному: 2 chapters, cancel+resume avoids 3 synthesis calls, one text edit synthesizes 1, take replacement/replay 0, five delivery presets; 12 chapters/24 lines, cancel after 6, 12 calls avoided, one text edit 1, take/replay 0, PCM dialogue export exact, 162881 frames; 6 chapters/18 lines, cancel inside chapter 4, resume 2 requests/7 avoided, replay 0, take delta 2300 frames. Synthetic PCM only; real voice, listening, NVDA, native keyboard, long duration NOT_RUN. Repeated fixtures across source revisions not additional independent scenarios. Full final route with authorized voice model, studio export and complete independent recovery remains OPEN.
- **OPEN — owner delivery and language gates.** Owner run 47508211384 still FAIL at six-minute SAPI step; subsequent backup dialogs, native egress-blocked runtime, 69 source/installed suites, real Search Center NVDA and final transferable ZIP NOT_RUN. Full document→library→search→citation on newest receiver, current 135-language per-feature execution, real neural quality/physical hearing, exact current native Windows/NVDA, production signatures and final installation all remain OPEN. Current receiver Studio run 47519209174 observed IN_PROGRESS, no PASS inherited.


## Поточний контрольний зріз — 05.12.2026

База зрізу всіх 18 вимог: `4288d9a5dc355df53c68a45bd377a3fa0e04ec29`, дерево `b93a849ab297993f6043c1af590dedd1a62a3925`. **Усі 18 фінальних напрямів OPEN.** Збережена нижче єдина матриця містить модулі, точки входу, критерії та історичні донорські докази; їхні попередні SHA/статуси не є новим прийманням.

- **DONE — інтеграція #2265 (source, не встановлений реліз).** Первинний Git readback merge `ad61c449258815dae18585184d6a70a7418cc18e`: батьки `5116da786502e6d1ff1aa18b32dceafccc15ce7c` і `434017f5d4af23fe96154e093a4beeafaa81af1b`; дерево `c5078b2b2c01501343dd718b11cf23ba00b173c0` тотожне дереву кваліфікованого head. Усі сім actual PR workflows на 434017f5 завершені SUCCESS: 47510050833, 47510050798, 47510050789, 47510050834, 47510050853, 47510050821, 47510050783. Окремого push/PR run на merge ad61c449 не знайдено.
- **DONE — незалежна звірка первинних Windows і Linux wire-журналів** [run 47510050798](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47510050798): [Windows job 145643017293](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47510050798/job/145643017293), [Linux job 145643017494](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47510050798/job/145643017494). У кожному знайдено 29 кінцевих pytest summaries, сума 1581 PASS, відсутні failed/skipped summaries, обидва jobs SUCCESS, checkout і QUALIFICATION_SHA = 434017f5. 46 adapter і 48 Qwen cases включені, не додаються повторно. Це source/wire evidence для перекладу, інтеграції та відновлення, не оцінка мовної якості чи реальної моделі. Однаковий tree дає identity proof, не новий запуск на merge SHA.
- **DONE лише merge — #2276:** `4288d9a5dc355df53c68a45bd377a3fa0e04ec29`, батьки ad61c449 і `85270d3fb50552ab0149b7ce24bab72551184176`, tree b93a849ab297993f6043c1af590dedd1a62a3925. Два змінені шляхи: audio/backup.py і tests/audio/test_res12_restore_tree_integrity.py, 14 нових callback cases. PR head має RES-07 SUCCESS і RES-05 SKIPPED; вони не доводять виконання цих 14 cases. Специфічний source/native restore test evidence НЕ ВЕРИФІКОВАНО; на 4288d9a5 run 47513636242 chapter source IN_PROGRESS під час перевірки. Нове дерево не тотожне #2265.
- **FAIL — повторно відтворений release-control timeout, не встановлений дефект SAPI.** #2141 закритий без merge; чинний product PR [#2227](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227) спрямований на carr-library, кандидат `a1a673d165efe63bc2c8995de2f4bc0398bb985e`, не receiver. [Owner run 47508211384 / job 145637243114](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508211384/job/145637243114) завершився FAILURE, повторивши [47506757848 / job 145632677690](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47506757848/job/145632677690). Прочитані обидва первинні журнали; однакова помилка: action 'Qualify SAPI voice identity against real prepared Windows audio' timed out after 6 minutes. Один завершений модуль уже зайняв 208.49s (попередній 197.12s); після нього пройшли інші модулі. `.github/workflows/resonance-owner-install.yml:175–176` (blob a4ed8de8c48d66543a665f11871a105d342d6759) обмежує багатомодульну команду до 6 хв, хоча `carr-library/scripts/ci_check.py:25` має 600s внутрішній suite deadline. Реальні assembly, Setup.cmd і shipped bootstrap (steps 8–10) SUCCESS на a1a; steps 12–22, у тому числі current native desktop, 69 source/installed modules, actual NVDA, final archives та recipient verification, SKIPPED. Жодного whole-owner PASS.
- **Патч-рекомендація для #2227, не застосований у product branch:** у точному іменованому step змінити лише `timeout-minutes: 6` на `timeout-minutes: 20`, залишити `python -B scripts/ci_check.py --jobs 2 ...`, усі selectors, inner deadlines, strict outcome gates і 240-minute job limit. 20 хв — інженерний запас, не доведений runtime bound; перевірити exact final controls і фактичний elapsed. Повторний CI NOT_RUN; broad composition має застосувати після злиття всіх актуальних компонентів. Не запускати фінальну збірку в цьому evidence-only пакеті.
- **Незакриті дії:** 1) прийняти #2265/#2276 та remaining corrections в один final source #2227, усунути outer timeout без зменшення suite; 2) перевірити повні маршрути документ → бібліотека → пошук → цитата та сценарій → голоси → дублі → сцена → експорт → відновлення на exact final source; 3) actual Windows/NVDA, language/model quality, hearing, права, підпис і відкат — окреме приймання. UI, TTS, cloning, pronunciation, OCR, ASR, translation, indexing/retrieval не успадковують PASS одне від одного; #2237 і #2243 залишаються окремими відкритими patch scopes.

Історичні записи нижче збережено без переписування; їхні попередні статуси не є поточними.


## 05.12.2026 — узгоджено чотири PR; exact-source приймання #2228

Receiver `7b923cb4b2bde1852bedd47c7c33fba8f3c3faea` (raw branch ref; earlier snapshots `cb62f6867e0ac98d1f54766b25cadf1b028782d2` and `b4700b4441e1b2f204ea91a332372da05a10309c` advanced during this run). Product #2141 candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` unchanged, mergeable=false. Since f8703c84 receiver +26 commits, 21 changed paths: 20 differing blobs, one absent candidate test. RES-07 11 paths (scoring, service, subtitle and smoke matrix), RES-03 six (production/publishing and regression), RES-14 four (installation completion and test). [Exact 21-path blob registry and integration handoff](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2141#issuecomment-7435645784). Complete non-truncated Git trees verified, not a proof of semantic equivalence.

**DONE — source acceptance evidence for #2228 donor only.** [Exact fc20ce75 run 47472683426](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47472683426), [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47472683426/job/145524752867) 266 unique strict module receipts / 14182 PASS; [Linux job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47472683426/job/145524753150) 63 / 2515 PASS. Zero FAIL/SKIP/pytest_exit in all 329 parsed receipts. Exact checkout lines independently inspected. Windows workflow admission 56, unique selection 20, required execution 19, strict JUnit 55, nested outcome 16, runner receipt structure 25, translation lifecycle 16 and language boundary 8 PASS (included). Academic source routes 6+4, research 5, production 32, integrity 10 PASS (included). Both jobs success; this corrects previous queued status, but does not certify the #2141 product-branch route (its old integrated workflow was skipped). Source-only, not final package, native NVDA, actual model inference, or complete manual routes.

**DONE — component source evidence on previous receiver cb62f686.** [RES-10 run 47499324903](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47499324903/job/145609551751): 29 unique strict receipts / 824 PASS, 0 FAIL/SKIP/exit; exact checkout confirmed. Windows reading-text publication and actual worker handoff skipped. New receiver-wide PASS NOT_RUN.

**DONE — reconciliation of four existing PR branches, code/fixture identity only; integration remains OPEN.** Each new commit preserves old PR head and exact receiver as two parents; no force update, no canonical branch changes, no duplicate PR. Twelve preimage comparisons (ten distinct paths) matched original base. Full tree comparison (3955 non-directory entries per tree) verified only authorized blob/mode changes:

- [#2228](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2228): `23e0ad01ec657653dda7cff1a350eb0545de93e8`, two paths, previous CI proven on fc20ce75 only.
- [#2237](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2237): `db9f64bda735bf2157927e279c0088f0a1caea11`, seven paths, indexing and search separate.
- [#2243](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2243): `99714f29a9e584fde23f227983e9154182dbbb20`, two paths, cancelled inventory.
- [#2249](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2249): `4fdc1e960eaf8cdb7745bdfff085a958d12aa805`, one test-only fixture, no dependency change.

Raw GitHub PR readback: four mergeable=true, all open, exact base 7b923cb4; none merged. #2237 and #2243 intersect two files; combine both changes, not whole-file replacement. On the combined candidate use `cd carr-library; python -B scripts/ci_check.py --jobs 2 tests/language_qualification/test_catalog.py tests/language_qualification/test_ui.py tests/language_qualification/test_res15_language_boundary.py`; use `python -m pytest -q tests/packaging/test_source_wheel.py -k development_sbom_matches_reviewed_inventory_and_root_revision` for #2249, and both exact-source CI jobs for #2228. Fresh candidate runs, native language indexing and cancellation, and the complete two production routes remain NOT_RUN at this evidence checkpoint. All 18 final rows remain OPEN. No final compilation, installation, listening, NVDA or signed rollback performed.


## 05.12.2026 — OpenVoice equal-ChangeTime gap and exact candidate receipts

Receiver snapshot `f8703c849c13904ae36734c599c8a8d8ffa12583` (+10 commits since 61e235b5); final readback `cb62f6867e0ac98d1f54766b25cadf1b028782d2` (+10 further commits, 11 RES-07 paths). Exact #2141 candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` unchanged; #2141/#2182/#2228/#2237/#2243/#2249 open and mergeable=false at initial read. Six new paths from the first interval were independently blob-compared (5 differing, one absent); second interval compare metadata verified, full blob readback NOT_RUN. [Detailed path registry and exact candidate patch](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2141#issuecomment-7434915061).

**FAIL → patch prepared (1/3/15):** candidate named voice guard lines 307–314 trusts unchanged file identity/ChangeTime; native [Windows fixture](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639375/job/145444440951) actually observed equal ChangeTime and failed at line 124. Synthetic real WAV rewrite with restored mtime, modeled Windows creation time and equal native ChangeTime: baseline 3 FAIL/4 PASS; patched 7 PASS/0 FAIL. Command `RES15_BASELINE=1 python -m pytest -q -p no:cacheprovider test_openvoice_equal_time_projection.py`; then same command without env. Reuse shared sha256_file; no external callback inside hashing, primary Stop stays first. Exact anchors verified 4/4; candidate/canonical #2212 named+test blobs identical, receiver differs. Twelve proposed integrated cases NOT_RUN. No native Windows fix claim; existing native case remains required. Long-clip cost/Stop latency and cache identity migration open.

**DONE — evidence audit (14/17), source only:** [provider framing](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639310) Windows/Linux each 20 distinct strict module receipts, 665 PASS, zero FAIL/SKIP/exit; [license/SBOM](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639501) each 16 distinct strict module receipts, 1488 PASS, zero FAIL/SKIP/exit (56 subtests separate); [native receipt](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639288) each 295 PASS using `python -m pytest --noconftest -ra -q tests/packaging/test_res14_pe_admission.py tests/packaging/test_res14_native_receipt_admission.py tests/packaging/test_native_launcher`. [Delivery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639186) each 119 and 129 PASS, also included in [update qualification](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639190) along with recovery and migration groups. Exact checkout lines verified in all ten job logs. Do not sum overlapping suites or inherit on receiver. Actual signed delivery, installer, rollback, NVDA and both full routes remain NOT_RUN; all 18 final directions OPEN.

## 05.12.2026 — новий receiver, фактичні Argos/OpenVoice FAIL

Receiver `61e235b52b523305811b56635bf6a1b6dccba387`; #2141 candidate `2adac96b248a8069cb4827fdd2613ec084357b9d`. All 18 final directions remain OPEN. Previous receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27` → current: six commits, six changed files; five differing candidate blobs plus one missing candidate path. [Exact blob comparison, candidate-only test patch and reproduction handoff](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2141#issuecomment-7434186749). Changes affect translation orchestration, state, structure, separator regression, HTTPS source workflow and its direct-input test. Receiver is not covered by the old candidate's receipts. #2141 and #2182 remain unmerged; prior #2228/#2237/#2243/#2249 are still open. No new source receipt for exact receiver found via push or pull_request run search.

**FAIL / patch prepared (requirement 9):** [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639337/job/145444440817) and [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639337/job/145444441186) checkout candidate SHA. Each OS: 19 unique preceding strict module receipts / 1225 PASS. Argos installed-evidence suite: Linux 466 PASS/2 FAIL; Windows 422 PASS/2 FAIL/44 platform SKIP. Both failures at tests/assistant/test_res09_argos_installed_evidence.py:406, unchanged en-uk and uk-en: expected 2 native observations, actual 4. scripts/res09_argos_installed_evidence.py:72–119 intentionally rechecks every member twice; mutation exits on first before/after pair. Proposed exact candidate test diff at handoff keeps the second production verification and requires two observations on mutation, four otherwise, with each pair bound to one held descriptor. Receiver does not yet include this candidate test. Local isolated projection of exact verify_member/verify_tree using synthetic real unbuffered files and simplified scan/identity/native adapter: 2 directions × mutation yes/no × native timestamp blind/observable; old assertion 4 FAIL / 4 PASS, revised 8 PASS / 0 FAIL. Full source test on candidate NOT_RUN. Reproduce: `python -m pytest -q tests/assistant/test_res09_argos_installed_evidence.py -k held_native_change_time_with_blind_stat` after applying handoff patch. Actual Argos translation inference/quality NOT_RUN.

**FAIL (requirements 1/3/15):** [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639375/job/145444440951) 1310 PASS/1 FAIL/2 warnings; [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639375/job/145444440588) 1311 PASS. Exact candidate checkout. In tests/audio/test_res01_named_openvoice_output_authority.py:124, native Windows ChangeTime remained identical after same-size rewrite and restored mtime. The fixture assertion aborts before intended InterruptedError is raised, so the intended cancellation condition is NOT_RUN in that case, not a proven runtime defect nor a Windows PASS. Require separate deterministic equal-ChangeTime mutation case and retain native check; investigate two Wave_write destructor warnings. Candidate test differs from receiver.

CI status of exact #2141 candidate: 3 failed PR workflows (source-trust, bilingual quality, OpenVoice), 4 skipped, two product push runs cancelled. No combined PASS; no actual NVDA speech, listening, final package, signature or rollback. The older evidence sections below remain scoped to their original SHAs; counts are not added across overlapping runs.

## 05.12.2026 — фактична відмова source-trust і три точні компонентні прогони кандидата

Receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27`; #2141 candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` (tree e4db193eb3d8c0a979c71a80ddc9b4b9844a584a). No combined PASS on receiver. All 18 final rows remain OPEN.

**FAIL / correction IN_PROGRESS — requirement 17:** [source-trust job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639181/job/145444440305), 29 PASS / 2 FAIL / 1 deselected in source-wheel step, exact checkout. Both failures at tests/packaging/test_source_wheel.py:382, stale reviewed_blob fixture. Actual Windows SBOMs 03aa5cd9b98e8c0e45c885d33d59bb6e7e6447bd and 5ff64eb6788fc059cad5b2b23559f2582414423b match receiver, candidate and merged [#1667](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1667) exactly. Removing only pypdfium2 5.13.0 selected wheel SHA256 47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb restores both historical JSON documents. Both lock blobs still match original test pins. Reuse exact fixture hunk from #2227 (different target, CI queued) in [#2249](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2249), commit 84fe5c7d1e3ce1d17f9a49fafc4b5149bc44f0c4. 22/22 actual fetched-data static checks PASS (11 each); full Python test NOT_RUN in this execution. Only test fixture changed, not SBOM/lock/license/production. [Integrator handoff](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2141#issuecomment-7433293755). Reproduce on patched source: `cd carr-library && python -m pytest -q tests/packaging/test_source_wheel.py -k development_sbom_matches_reviewed_inventory_and_root_revision`. Require new exact-source CI before DONE.

**DONE — evidence audit, requirements 10/11/15/16:** [RES12 run 47448639266](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639266), Linux job 145444440561 and Windows 145444440963, each 45 unique strict receipts / 1066 PASS / 0 FAIL/SKIP/exit. Exact checkout confirmed. Windows actual source-only native Save All/Close/Ctrl+S: 98 checks each EN and UK, exact source receipt, NVDA/physical keyboard/installed NOT_RUN. `python scripts/ci_check.py --jobs 2` with logged selectors. Component scope, not full document→search→citation.

**DONE — evidence audit, requirement 9:** [RES09 run 47448639206](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639206), Windows job 145444439925 and Linux 145444440285, each 27 unique strict receipts / 1388 PASS / 0 FAIL/SKIP/exit. Exact checkout confirmed; `python scripts/ci_check.py --jobs 2`, plus explicit `--allow-loopback` cohort. Source wire/literal contract, not actual translation quality.

**DONE — evidence audit, requirement 1:** [OmniVoice run 47448639169](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639169), Windows job 145444439859 1990 PASS / 1 SKIP, Linux job 145444440410 1991 PASS. Windows skip: tests/audio/test_omnivoice_silence.py:133 POSIX replacement only; Windows retains deny-write/delete handle. Exact checkout confirmed; source-only, not neural voice inference/listening.

Both integrated source jobs for #2141 skipped; [#2228 run 47472683426](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47472683426) remains queued. No compilation/installation, no full assembled routes, no hearing, no NVDA or signed rollback performed here. Counts overlap; never sum across jobs. Current evidence applies only to its exact candidate.

## 05.12.2026 — завершення скасованої інвентаризації голосів (ТЗ 1, 16, 18)

Receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27`; #2141 candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` unchanged. The two touched blobs match on both trees: language_matrix.py `e779374c9c428d1c02ff0ab454773be1c05e32b7`, test_ui.py `816dcd631d0722c4db85fddea092492749d1addb`. #2237 changes different hunks. 

**DONE — isolated reproduction and code correction; integration OPEN.** [PR #2243](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2243), candidate `c752f0bc22afab8c818efa9cc3622a1fd8e0a3d8`. Ordinary Refresh installed voices → request_voice_inventory → collect_installed_voices (receiver lines 46–69): cancellation during registry.voices or registry.notices still returned a publishable inventory. Recheck after voice enumeration and immediately before returning the validated inventory. No registry replacement or automatic binding. Existing test_ui.py now contains three cases, selected by Windows integrated source workflow. Local exact-function projection (1418 chars FNV-1a32 e6a6cfd3, synthetic registry and inventory dataclass) `BASELINE=1 python -m pytest -q -p no:cacheprovider test_projection.py`: 2 FAIL / 1 PASS; patched: 3 PASS / 0 FAIL. GitHub compare reports two changed files, four production lines and 32 test lines, no deletions. Full repository tests and native GUI callback race NOT_RUN. Next: `cd carr-library; python -B scripts/ci_check.py --jobs 2 tests/language_qualification/test_catalog.py tests/language_qualification/test_ui.py tests/language_qualification/test_res15_language_boundary.py` on combined candidate, then native cancellation/restart. No real voices or NVDA accepted here.

#2141 integrated source run 47448639232 still skipped; #2228 run 47472683426 queued; #2237 has queued RES-07 run 47478596746, not a language-specific result. No full-source PASS inferred. All 18 final gates remain OPEN. No final build/install.


## 05.12.2026 — окреме приймання індексації (ТЗ 12, 16, 18)

Receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27`; product #2141 candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` unchanged. Seven target blobs identical on both trees (complete non-truncated tree listing); #2141, #2153, #2182, #2228 have no intersecting language paths. #2228 exact CI [47472683426](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47472683426) remains queued; #2141 exact integrated run 47448639232 skipped, 16 other product workflow runs queued and three other skipped at observation; no receiver-wide PASS.

**DONE — isolated language capability contract reproduction and code fix, pending integration.** [PR #2237](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2237), candidate `bbb1d1d428436a6b60e2e823b6d94007bca60d46`. At receiver catalog.py:26–33 omits indexing, so RunEvidence rejects a separate indexing observation and the ordinary language dialog cannot show/filter its independent status. Added exactly one capability ID (25 vs 24), EN/UK labels, three parametrized existing controller regressions, updated native smoke/assertions and language docs. Existing 135 canonical IDs, snapshot hashes, declaration fields, all 24 prior capability IDs and v1 evidence format preserved. No new index or catalog. Indexing evidence never qualifies lexical/semantic retrieval and vice versa. Static 25 ordered unique IDs / 25 EN labels / 25 UK translations PASS; all 7 changed paths verified by commit.

Exact extracted capability tuple, parser and matrix row-loop (FNV-1a32 422/dcc4bb12 → 434/9e9ac534, 1876/b0a632ad, 1800/72017f67) projected onto synthetic 135 IDs and stub locale/catalog/voice boundary. Local `BASELINE=1 python -m pytest -q --tb=no -p no:cacheprovider test_projection.py`: 6 FAIL / 5 PASS; patched `python -m pytest -q -p no:cacheprovider test_projection.py`: 11 PASS, 0 FAIL. This checks metadata admission only. Full repository language tests, actual index construction/recovery, native smoke, actual NVDA, real per-language retrieval/quality, final compilation/install NOT_RUN. Next: `cd carr-library; python -B scripts/ci_check.py --jobs 2 tests/language_qualification/test_catalog.py tests/language_qualification/test_ui.py tests/language_qualification/test_res15_language_boundary.py` on exact candidate; integrate alongside #2228 on one agreed receiver. All 18 final gates stay OPEN.


## 05.12.2026 — RES-15: admission повного продукту

Receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27`; #2141 exact candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` unchanged, 225 candidate / 29 receiver commits since `41c03bfd`. Compare response capped at 300 files, not a complete tree audit. [Integrated source run 47448639232](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639232): both jobs skipped (Windows 145444442346, Linux 145444511066). Two previously queued product runs now completed CANCELLED: [qualification 47448711593](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448711593) (both OS), [producer 47448624967](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448624967) (Windows). No PASS or cause of cancellation inferred.

**DONE — isolated job-admission defect reproduction and candidate fix; integration OPEN.** On both receiver and product candidate, exact workflow blob `b1499631c1d3966369a0b81b1237c876f64a7742`, .github/workflows/res15-integrated-source.yml lines 53 and 520, omits same-repository `resonance/product-completion-` from PR admission; existing exact test prefix contract omitted it as well. [PR #2228](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2228), base `098aabc543b7abf463f89a4b183ca9e76cee3f27`, candidate `fc20ce75b2863dc835156a3583605c6ce4213d9f`: workflow `6f2bbfb59afe90f31d041784a58d1f959936384d`, test `f40e7d992f6e56ef06d86a0d0727e02920fb4a30`, verified exactly two changed files. Both existing job conditions now admit the product prefix without relaxing the same-repository guard or exact SHA checkout. Four mutation tests reject missing product prefix or removed repository guard, both OS job definitions. #2153 has disjoint trigger path and placement hunks; do not overwrite either. No push-trigger expansion.

Static expression truth table directly parsed from exact fetched workflow: 14 PASS / 2 FAIL before; 16 PASS / 0 FAIL after (two jobs × 8 scenarios including foreign repository, existing permitted prefixes, unrelated branch and push). Local actual pytest on isolated source fragments: `cd /mnt/data/res15-product-admission && BASELINE=1 python -m pytest -q -p no:cacheprovider -k exact_source_pr_admission --tb=no` 2 FAIL/4 deselected, exit 1; `python -m pytest -q -p no:cacheprovider` 6 PASS, exit 0. Fragment lengths/FNV-1a32 checked against GitHub: patched exact admission tests 2015/0cee77eb and added tests 1114/95923124, conditions before 327/0fc39925 and 328/412f7e0f, after 391/c6d235ea and 392/4a94e5d4; checkout 194/bf8c4095. This is not a live Actions expression engine or full-package test. Local full checkout NOT_RUN (GitHub DNS failure). [New exact-source CI 47472683426](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47472683426) queued. Do not equate admission repair with actual source qualification of #2141. No final compilation/install started here; real inference, acoustic quality, NVDA and signing/rollback NOT_RUN. All 18 final rows stay OPEN. Next: integrate the two exact changes in the composed candidate, execute source gates and the two complete routes at one shared SHA.


## 05.12.2026 — RES-15: повторне HTTPS приймання та мовний контракт

Exact receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27` unchanged; #2141 frozen candidate `2adac96b248a8069cb4827fdd2613ec084357b9d` unchanged. Both PR #2141 and matrix #2182 report open, not merged, mergeable=true. Divergence from 41c03bfd: 29 receiver / 225 product commits. No final direction DONE.

- **DONE — ТЗ 14/17, corrected source qualification on exact donor** `282a4b9b6701099f3a998d7da5b10ac9f113e76d`, [push run 47437693689](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47437693689), [Linux job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47437693689/job/145406976106) and [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47437693689/job/145406976300) both SUCCESS. Independently parsed primary logs: exact checkout SHA verified in both; 8 distinct clean suite receipts and 279 distinct PASSED node IDs per OS, no failure/skip/pytest_exit in receipts. 31+25+25+27+31+55+52 offline = 246; TLS 33 = 279, not 558 unique tests. Previously observed donor workflow FAIL preserved; corrected workflow now actually completed. Commands from logs (cwd carr-library): `python scripts/ci_check.py --jobs 2 tests/security/test_updates.py tests/security/test_res14_real_tuf_roles.py tests/security/test_res14_release_review_binding.py tests/security/test_res14_download_identity.py tests/security/test_res14_update_path_identity.py tests/security/test_res14_cached_metadata_limits.py tests/security/test_res14_update_commit_authority.py` and `python scripts/ci_check.py --allow-loopback --jobs 1 tests/security/test_update_https.py`. Synthetic local CA/TLS, cancellation, signed metadata and protected commit tests; not production signing or installed rollback.
- **DONE — exact receiving boundary:** all 8 test blobs, 2 directly changed production blobs (update_transport.py, update_http_worker.py), and workflow blob 977ae0aeaa69f47c4764dd63b66e2acdb58c4cce identical donor→receiver (11/11). Compare shows donor is ancestor, receiver 34 commits ahead; runner differs donor a6f87f1ae257e95897f27e88760e6e8acc0dd0b0 → receiver 5500629a459b0079c902f8f794acfd71ebf9e0d5 → product e23c81a2ed369498cb2eb5e098a3b75e3510e9c8. Product preserves 7/8 test blobs but not HTTPS suite, two production files, workflow or runner. No full receiver/product PASS inherited.
- **DONE — ТЗ 18, independent static canonical catalog contract:** fetched exact selected snapshot caea8c5a8a5698971d75a565cba9a5a9c00b411f and resource audit 8081b24c7c33eff578e7896052d4221cfff8c684, both equal catalog.py pinned Git blobs. Reparsed NFC labels split at last em-dash: 135 distinct entries, 151 regional associations, zero duplicates within a region; six region counts 37/4/8/54/39/9 (first explanatory heading has no entries). Upstream audit reports 125 entries with resources, 10 missing, 0 acoustic Windows/NVDA tests. Do not equate reported resources with installed or verified languages. This independent source-data check did not run Python load_catalog or verify the pinned SHA-256 bytes.
- **DONE — ТЗ 16/18, independent static UI/catalog contract:** catalog.py c918b98eabfe207a9ad5d42e2cab697b142e57e7, ui/language_matrix.py e779374c9c428d1c02ff0ab454773be1c05e32b7, ui/language_matrix_labels.py b4d46f742841934466ccf0601328c6c61f91f932, both snapshots above are identical on receiver and frozen product (5/5). Catalog has 24 capability IDs, UI exactly 24 with no missing/extra, all 24 capability and all 6 status labels have Ukrainian mappings. Catalog.py:548–553 explicitly preserves declaration_status and sets observations to executed, never verified by import alone; :356–389 validates observation shape/hash syntax but does not confer qualification authority. Separate UI, TTS, cloning, phonemization/stress/tone, OCR, ASR, translation, lexical and semantic retrieval remain distinct categories; there is no separate index execution category in this catalog (indexing evidence must be explicitly retained with retrieval route). Runtime UI, actual installed voices, acoustic tests, per-language indexing and retrieval remain NOT_RUN here.
- **OPEN — integrated qualification admission:** frozen .github/workflows/res15-integrated-source.yml blob b1499631c1d3966369a0b81b1237c876f64a7742: both jobs skipped on [47448639232](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639232); PR job condition permits only resonance/res15-pr-*, resonance/res15-qualification-* or resonance/res03-stem-label-authority-* heads, while #2141 head is resonance/product-completion-20261204. A skipped job is not proof of failure of application tests and not a PASS. Existing dedicated [product source/installed run 47448711593](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448711593) both jobs queued; [Windows producer 47448624967](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448624967) job queued. Existing #2183 PR run 47437719007 and #2207 47453908009 both queued. Use one reconciled candidate with explicit source admission, not a broader silent skip; preserve original frozen evidence. Do not start a build here.

Next: (1) integrate reviewed drift and selector guard in #2141, then ensure exact source qualification admits its replacement candidate; (2) execute document→library→search→citation and script→voices→takes→scene→export→restore on that SHA; (3) retain separate model/version/rights, native menu/keyboard/NVDA, listening, signed installation and rollback evidence. No new Python source tests, full checkout, native or final compile/install executed in this cycle; primary CI log audit and static data checks only. All 18 final directions OPEN.

## 05.12.2026 — актуальний зріз RES-15: HTTPS, vault та відставання frozen product

Receiver `098aabc543b7abf463f89a4b183ca9e76cee3f27`; frozen candidate #2141 `2adac96b248a8069cb4827fdd2613ec084357b9d`. Compare від попереднього receiver 016b36f8: 4 commits / 5 paths; від спільного предка 41c03bfd: 29 receiver commits, product 225 commits divergent. Усі 18 фінальних напрямів та окремі мовні категорії OPEN; наведена нижче матриця та попередні зрізи зберігають історію, не присвоюють новому SHA PASS. RELEASE_PLAN_UK.md підтверджує 0/18, WORK_STATUS_UK.md розрізняє компонентний DONE і final IN_PROGRESS.

- **DONE — незалежний аудит донорського HTTPS suite** #2154 `3592af7bce687e884b609eb2d3401eb223f774e8`, [run 47428732423](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428732423). Прочитано primary logs Linux job 145376056199 та Windows job 145376056829: у кожному 8 унікальних чистих receipts, 31+25+25+27+31+55+52=246 offline PASS, 33 TLS PASS, усього 279 на ОС, 0 failed/skipped/pytest_exit. Не 558 унікальних тестів. Обидва jobs FAIL на shell grep, що вимагав рівно 24 замість 33; log exit=1. Не переводити workflow FAIL у PASS. Команда TLS: `python scripts/ci_check.py --allow-loopback --jobs 1 tests/security/test_update_https.py` з carr-library.
- **DONE — exact receiving blob comparison**: усі 8 suite test blobs і 2 змінені production blobs на receiver дорівнюють #2154. У порядку test_updates, test_res14_real_tuf_roles, test_res14_release_review_binding, test_res14_download_identity, test_res14_cached_metadata_limits, test_res14_update_path_identity, test_res14_update_commit_authority, test_update_https: `208c52a6a98647850c2dcb839f74c9cf3123262b`, `23deecc34557c9760cc0fa4a4d33ac73cf23513b`, `6ecc456a8de20888d2ab37285c14932c0726a773`, `16a5d7abd258658f2ab5c4531f1b6d9030a69af3`, `88e376c3665e050c1a9308e164de052bd8ec46f0`, `8fcc2470bd23fe0c0e841f5ec029c0eb3b8b222f`, `b7d6df0555fe9fa0afb7485e9b7b01378c183ec7`, `a70ac606805c1dd97b398416d6b7b160850cd390`. update_transport.py `80b191c184a25a9f18badafdcd6ac6296ab9a655`, update_http_worker.py `0e5fcaa5da6eab9ea932ad9a0728491aaa8eb9f4`. ci_check.py **differs** donor `ab2903749c2d669a324213fa2fcf72b37486cc2a` vs receiver `5500629a459b0079c902f8f794acfd71ebf9e0d5`; no inherited full PASS. #2183 merged at exact receiver; new #2183 head 282a4b9b PR run 47437719007 and push 47437693689 queued; no run on merged SHA returned.
- **DONE — isolated receipt predicate replay**: exact current res14-configured-https-source.yml line 67 regex and >=33 predicate projected into Python unittest. 10/10 PASS (33 and 34 accepted; 24, 32, missing, duplicate clean row, failure, skip, nonzero pytest_exit, wrong path rejected). Static predicate only; shell/CI and actual TLS were NOT_RUN locally. Does not independently prove admission of mixed failure/clean logs; ci_check exit and pipefail are separate prerequisites.
- **OPEN — product drift for requirements 14/17:** five paths differ from frozen candidate: update_http_worker.py (product blob 499f63d4386441cdc9fabfec52d3e373094b4c73), update_transport.py (f18507117ed6597faafa157a2f85ccacffb2286a), tests/security/test_update_https.py (d34e3fe77db54145e39d9f280edaa0cc453f978c), .github/workflows/res14-configured-https-source.yml (ad4460178506105ef8b4416282b915dd03638610 vs receiver 977ae0aeaa69f47c4764dd63b66e2acdb58c4cce), .github/workflows/res14-provider-receiver-source.yml (cd509ad3e19ee3a813e26cd60fbdd03e82c03643 vs receiver 078bd11b960c1f9af1b731c83c71378d486bd4ed). Product transport creates transfer deadline at session (line 72), receiver _OperationGuard at lines 26–40 and call boundary lines 64–71; product worker lacks receiver _tls_context at line 62. Product TLS receipt gate still requires exactly 24. #2207 merged 1fe25b4a, candidate cff1cd72 run 47453908009 queued; product does not select comprehensive native vault admission via strict JUnit gate (receiver lines 113/119). #2214 owns further trigger coverage; no duplicate implementation here. Reconcile without replacing independent frozen product changes; requalify affected security route and strict vault gate at new joint SHA.
- **OPEN — exact current Windows product**: [47448624967](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448624967) job 145444395116 QUEUED; [47448711593](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448711593) jobs 145444688922 and 145444689222 QUEUED. No current native result. #2141 and #2182 open/not merged; mergeable=false reported (not proof of particular file conflict). Main and canonical branches untouched. Local git ls-remote failed DNS github.com; no full checkout, source test execution, actual models, manual NVDA/hearing, final compile/install or signed rollback performed here.

Next: (1) reconcile five new drift paths with #2141 while preserving frozen original evidence; (2) obtain exact #2183/#2207 and shared candidate CI and two assembled routes; (3) retain separate current native NVDA/model/hearing, signed artifact and rollback gates.

## Поточна авторитетна матриця — 04.12.2026

База зрізу: `8023c99ec1e6baed26c3cc78c979a73fee2f4847` (merge #2078). Докази нижче залишаються прив'язаними до окремих донорів і точних журналів; PASS у донорі не означає PASS на новому receiver. Спільний CI саме цього receiver, реальна акустична оцінка, фізична клавіатура/NVDA, фінальна збірка, підпис і відкат — NOT_RUN. Усі 18 фінальних напрямів залишаються OPEN. Попередні таблиці нижче — лише історія доказів, не додаткові поточні матриці.

**Поточний зріз 05.12.2026 — receiver `016b36f80149c2f756538dbb7f9a535512d5008a`; окремий кандидат #2141 `2adac96b248a8069cb4827fdd2613ec084357b9d`.** Compare з 41c03bfd: 25 нових комітів, 47 змінених шляхів, receiver не є перевіреним product candidate. Усі 18 фінальних напрямів OPEN. Попередні статуси та SHA нижче історичні. Цей запис — незалежне читання GitHub blob ID і збережених первинних логів/JUnit, не новий запуск тестів. Окремо обчислено SHA-256 точних UTF-8 bytes 10 доказів: ASR before/after.log, parity full.log/full.xml, transcript pr2170-review-linux.log/.xml і чотири actual-replay inputs (logged-arguments.log, original-json-lines.log, product-report.json, standalone-report.json). 10/10 збіглися з receipt; усі заявлені розміри також збіглися. Незалежний hash verifier пройшов стандартний SHA-256 abc self-test. Local source execution NOT_RUN: git ls-remote не зміг resolve github.com, репозиторій доступний лише через GitHub connector, немає повного checkout. Старі тести не зараховувати за нові.

- **DONE — ТЗ 7, джерельна перевірка ASR score admission:** [review.json, before.log, after.log](res07-asr-score-review-20261205/), donor `5b6a5d223358c688da810112c68119ab101d92fe`. Обидва актуальні blob ID helper/test збігаються з receipt: `a8d5b5522b397df0c2b9525845fede0261ce174f`, `8612fe37e508457c366acae4f8cfd3e74aab31c1`. Логи підтверджують 24 FAIL/44 PASS → 68 PASS, 0 SKIP; команда `python -B -m pytest -q -p no:cacheprovider test_public_asr_quality_matrix.py`, standalone qualification, synthetic observations only. Candidate #2141 helper досі старий `8554461ceddc6170bb21fc403d9261d64a08a216`; не переносити PASS. ASR інференс/акустична якість NOT_RUN.
- **DONE — ТЗ 7, DER report parity admission:** [#2199 receipt and logs](res07-native-parity-review-20261205/), donor `a3a68eb38f245eca6740d7b2aab3e4ab04cfbb91`; обидва receiver blobs `8097b5df544405377e1c0a9be6af957f2021503f`, `06fa9ba5b74c0a85ee027080308f29ec14c3bb0e` збігаються. full.log: 30 PASS + 39 subtests (JUnit 69 records, 0 fail/error/skip); не 69 різних тестів. Команда `python -B -m pytest -q -rs scripts/qualification/res07/test_product_diarization_probe.py` (original also --junitxml). Candidate helper старий `32f31a6610a1bc9e5c159eeb6f16b42e4a7cac60`. Historical native/product replay [receipt](res07-native-parity-review-20261205/actual-replay/receipt.json) PASS only normalized observations; actual model run 47419011128 on 78c3ab2 had DER 0.23731471535982815 (23.731%), 3/4 speakers, FEO072 recall 0. Acoustic quality remains FAIL for that historical sample, current inference NOT_RUN. Do not equate stricter report acceptance with acoustic repair.
- **DONE — ТЗ 7, verified transcript review integration:** [#2170 retained independent review](res07-transcript-review-20261205/pr2170-independent-review.json), donor `4a9b5751d67abca18ea03b2f24712e6b0611ff07`. Log + XML independently read: 243 PASS, 1 intentional native-Windows SKIP, 0 fail/error, 244 cases across 8 modules. Six of seven receiver source/test blobs match exact donor; `tests/test_transcription_service.py` differs (`8e3444f2b0c42e52c5771023612e86c57e9cacde` → `6355fbaac968873bf30997c321958a99ac39e4ab`): former line 277 Linux skip decorator removed, deep Unicode job now admitted on Linux. Exact current service regression NOT_RUN here, do not claim 244/244. Candidate #2141 transcription_quality/service/dialog blobs `4f89889ace1fd8556d4bd71ae1a2f8a467febcb3` / `3660bf75ac484301672fc6ec3a76250a3b981750` / `39d0b4ef5b3139523373a289536638131f45fafc` differ from accepted receiver. Preserve canonical runtime setup while composing the reviewed changes.
- **OPEN — composition drift across ТЗ 3/6/9/14:** exact receiver→candidate blob pairs: `audio/publishing.py` 790c948→b36e00e; `assistant/local_tools.py` 90f6bcf→1b36d8f; `ui/translation_dialog.py` 81f1d9e→4aec766; `providers.py` 1a91bfe→db31a91. Four late receiver fixes are not exact candidate bytes; semantic equivalence not assumed. Reconcile all four and RES-07 without losing candidate-owned changes. Candidate runner remains e23c81a and test 01b0779 (same as prior function-selector defect observation). Existing #2141 owns that correction; no new competing implementation.
- **OPEN — exact current CI:** #2141 product producer [47448624967](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448624967) pending; source+installed matrix [47448711593](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448711593) queued on 2adac96. No new successful current candidate execution at observation. PR workflow [47448639232](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47448639232) skipped, not PASS; no push runs returned for exact receiver. #2141 was open/not merged/mergeable=false when observed. No producer triggered by RES-15. Current UI/NVDA, actual model quality and delivery remain NOT_RUN here.
- **Next gate:** one exact composed SHA with all late receiver fixes and selector admission; source tests for both document→library→search→citation and script→voices→takes→scene→export→restore, including repeated Stop and changed-input receipts; then separate native model/keyboard/NVDA/listening rights and signed installation/rollback. Do not treat queued build as permission or accepted output. `RELEASE_PLAN_UK.md` still reports 0/18 final DONE; `WORK_STATUS_UK.md` contains bounded historical component DONE only. No final direction closed here.

**Оновлення 05.12.2026 — receiver `41c03bfdc9db488078abfc6799e6b269683f3885`, product candidate `bc07425f33c366f40dd63f84608cece7b10b961d`.** Receiver випереджає bcf24e3 на 6 комітів / 9 змінених шляхів; матриця на receiver не змінена. GitHub повідомляє #2141 mergeable=true, open, not merged (попередній конфлікт більше не є поточним статусом). Усі 18 фінальних напрямів OPEN.

- **DONE — незалежна звірка цілісності shared spawn receipt:** [acceptance.json і первинний журнал](resonance-shared-spawn-guard-20261204/). Обчислено SHA-256 отриманих exact-receiver UTF-8 bytes для runner, нового spawn-тесту, workflow та source-composed.log; усі 4 збіглися з receipt. Дві унікальні квитанції: test_ci_check_spawn_origins.py 3 PASS, test_ci_check.py 54 PASS, 0 FAIL/SKIP/exit; 37 subtests окремо. Історична команда `python -B scripts/ci_check.py --jobs 2 tests/packaging/test_ci_check.py tests/packaging/test_ci_check_spawn_origins.py` (base 33685d4 + overlay, Linux CPython 3.12.16/pytest 9.0.2); не новий повний receiver-прогін. Candidate зберігає exact spawn test, ingest workflow, log та consolidation code/test blobs; runner 5500629→e23c81a і test_ci_check.py 8d0e0b9→01b0779 відрізняються. Старий PASS не покриває нову selector admission.
- **FAIL — відтворений дефект candidate, не receiver:** `scripts/ci_check.py:377–392,497–510`: file.py::test_function підтримано у run_suite, але main розв'язує увесь selector як псевдошлях. Повний модуль + його функція допускаються двічі; symlink alias функції не нормалізується. Локальна ізольована проєкція exact admission: BASELINE=1 python -m pytest -q --tb=no -p no:cacheprovider test_selector_identity.py → 4 FAIL / 6 PASS, exit 1; після підготовленої заміни (path, function) → 10 PASS / exit 0. Два реальні синтетичні pytest child виклики дали 2+1 PASS для лише 2 унікальних тестів; виправлена admission зупинилась до запуску, exit 2. Повний кандидат NOT_RUN. [Точна заміна і регресія в існуючому #2141](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2141#issuecomment-7427096643), патч підготовлено, код не комічено. Не створювати дубль product PR.
- **OPEN — exact-head execution:** [focused producer 47446464417](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47446464417) failure, jobs API порожній, причина не підтверджена; [integrated PR 47446476998](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47446476998) обидва jobs skipped; [product qualification 47446466133](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47446466133) Windows/Linux queued; [#2153 47428642281](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428642281) queued. Exact receiver push runs не повернуто. Немає нового фактичного приймання обох наскрізних маршрутів, усіх меню, мов, моделей, фізичного NVDA, підпису або відкату. До дозволу фінального складання: виправити selector admission, отримати exact candidate source receipts та незалежно перевірити обидва маршрути. Складання/інсталяцію цього циклу не запускали.

**Оновлення зрізу receiver — `10287478d97f52aae6e66f4bc6344e64266801be`, tree `f0c7504d2b5de6b0a580817d0715ca1f7a2fbbac`.** Таблиця нижче зберігає базу історичного зрізу 8023c99; цей додатковий доказ не замінює її донорські SHA. На поточному receiver GitHub Actions не повернув жодного run з точним head SHA. Тому поточний повний receiver — NOT_RUN, а не PASS. Усі 18 напрямів OPEN.

- **DONE — повторне незалежне читання #2127:** [run 47425555094](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47425555094), donor `821f6c411a4ef0b2f0e4c5501bdba2d590da4d3b`. [Windows job 145365002873](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47425555094/job/145365002873): 265 distinct required-suite receipts / 14156 PASS; [Linux job 145365002479](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47425555094/job/145365002479): 63 / 2504 PASS. Parsed all PASS receipts, distinct selector identities within each job, all failure/skip/pytest_exit counters zero; overlapping cross-OS counts not summed. Windows includes 20 unique-selection, 52 workflow-admission, 55 direct-JUnit and 25 receipt-structure PASS. Merged as `3ac6c43480c36b0e09c14b7eb2a7e0093f52d09a`. Receiver runner blob `a6f87f1ae257e95897f27e88760e6e8acc0dd0b0` and runner test blob `8d0e0b9392863631cc5b6e7c503eee857688fad2` identical to donor; historical matrix blob also identical. Workflow changed (donor `bcc4c842f3c41590239c174417d2ce9c7e9f0b3f`, receiver `b1499631c1d3966369a0b81b1237c876f64a7742`), so no whole-receiver execution claim.
- **DONE — correction to the historical SAPI4 FAIL above/below:** [#2113](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2113) merged `b3e193f8b02ed7df7d2abfc680af7e7d7279a198`. Exact donor `f044247b890ac9f82535fee54e7c56f6668164d6`, [job 145338324106](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47417878082/job/145338324106), 76 unique receipts / 3035 PASS, 0 FAIL/SKIP/nonzero pytest_exit. SAPI4 contracts 56, native ABI 4, setup 5 included. Unavailable-status regression test blob `9ea7fc8039256b5e81f0f9158711481c4e1affbe` matches receiver; workflow differs. Licensed compatible SAPI4 voice, hearing and NVDA remain NOT_RUN here. Historical failure retained, no fresh receiver verdict.
- **DONE — current-schema route donor #2153, not merged:** `7408105ee96f410d0133a2d812f3955eef6c94da`, [run 47428608365](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428608365), jobs Windows 145375604100 and Linux 145375604421 each 6 unique receipts / 427 PASS, 0 FAIL/SKIP/nonzero exit. Includes EPUB import 13, edition snapshot 6, mixed corpus 1 per OS. [run 47428608278](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428608278), jobs Windows 145375604382 and Linux 145375603912 each 15 unique receipts / 460 PASS, 0 FAIL/SKIP/nonzero exit. The primary integrated qualification for #2153 was still running/pending when checked; no duplicate implementation or integration attempted. These are source routes, not native installed end-to-end.
- **DONE — exact retained installed recovery receipt readback:** [summary](resonance-ingest-installed-20261204/summary.json), source `0de2873f7fb594bd6821652241f2223f04434142`, tree `a02a2e64275abe746084b762750b63677efe5b72`, Linux fresh wheel, 51 PASS / 0 FAIL/SKIP, installed gate exit 0; 42 loaded origins reported inside installed wheel, 477 Python files, wheel SHA256 `8170392ee3143554c8a96c11873d072810449e1e7d7d154e38a7a74012f17939`. This is a readback of retained proof, not another installation. Native Windows explicitly NOT_RUN.
- **OPEN — composition:** [#2141](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2141) is open and GitHub reports mergeable=false. Its 798 changed paths do not include this matrix; it owns broad source/delivery composition. Historical #99 merged; #152/#173/#199/#200/#201/#202 remain open at the checked moment. No conflict resolution, final build, installation or merge attempted in this evidence-only update.

**DONE — #2078:** [кандидат 4ed66f92](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/4ed66f92dbd5ae38bd87b818e5a1e8b040824f54), [run 47387954899](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47387954899): Windows 261 унікальна квитанція / 13543 PASS, Linux 61 / 2087 PASS, нуль FAIL/SKIP/pytest_exit. 322 квитанції незалежно звірено. Windows admission 33 PASS, SQLite transaction 12 і V2 migration 18 на кожній ОС, DOCX root 4 та text paths 10 Windows. [PR review](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2078#issuecomment-7420410357); [merge](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/8023c99ec1e6baed26c3cc78c979a73fee2f4847), три blob SHA кандидата збігаються з інтегрованими; 33 паралельні коміти на останньому перед merge receiver збережено. Команда CI: `python -B scripts/ci_check.py --jobs 2` з явними селекторами. Перевірка не є новим запуском на merge SHA.

**DONE — #2099:** [точний кандидат 344bedb](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/344bedb15add5e82f4f432c890e4333dc62fb3ed), [run 47408058322](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47408058322) та [mandatory PR 47408161003](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47408161003): 263 унікальні квитанції / 13694 PASS Windows та 63 / 2215 PASS Linux у кожному з двох прогонів; 652 квитанції звірено, повтори не нові тести; FAIL/SKIP/exit=0. EPUB order 69, navigation 53, import 13 PASS per OS; Windows admission 52 PASS. [Review](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2099#issuecomment-7423299347), [merge 456d555](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/456d5552a3da9cb5a3b32236f301138537c71933); all three blobs identical. 62 intervening receiver commits, no overlapping changed paths. No receiver-wide PASS inherited.

**FAIL / partial PASS — SAPI4 integration:** [post-integration Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47408610706/job/145305778296), exact e28b7e16: 76 distinct receipts, 3032 PASS / 3 FAIL / 0 SKIP; failures only old unavailable-status expectations (segment_limit/cache_identity/synthesize). SAPI4 contracts 56, native ABI 4, setup 5 PASS (included, not real licensed voice synthesis). [RES-02 #2113](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2113) owns the correction; fresh candidate not certified here. SAPI4 actual installed compatible voice, sound quality and NVDA NOT_RUN.

**Source gate correction (candidate, local projection):** exact ci_check.py main before/after matched length/FNV-1a32 2072/f2ea3d36 and 2290/5bf05746. A required parent directory plus child file/directory inflated receipts and executed duplicate tests. Real temporary synthetic pytest children under projected main: 4 FAIL / 6 PASS before; 10 PASS / 0 FAIL after; two orders × file/directory rejected before child launch. Disjoint paths and single-directory input retained. Three historical parallel fixtures used identical paths, contradicting existing duplicate guard; now distinct fixture files. Six focused actual runner regression methods selected in both existing source jobs; exact full-tree/Windows tests NOT_RUN at publication. No product runtime change. All 18 rows retain OPEN.

**FAIL — реальний LangID probe:** [run 47387009811](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47387009811/job/145229918284), `1ae571ab340d3cec88686665153747cd56e65a19`, `scripts/res02_langid_source_probe.py:159`, UnicodeEncodeError cp1252 під `python -I -B` після запису UTF-8 result.json. Локально відтворено 4 помилки; зміна лише stdout JSON на ensure_ascii=True зберігає 16/16 Unicode round-trips (cp1252/cp437/ascii/UTF-8 × 4 рядки). [Точна рекомендація до #2052](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2052#issuecomment-7420458848). Probe відсутній на receiver; фактичний класифікатор не прийнято на підставі цього невдалого запуску.

| № | Модуль / звичайний вхід | База | Критерій | Перевірений доказ (донор) | Незакрита дія |
|---|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | `8023c99` | Дозволений референс, один профіль і різні мови, стабільна ідентичність | OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS; реальний короткий en/uk OmniVoice CPU/AVX2 PASS; довга baseline CPU FAIL, окрема довга AVX2 PASS (точні донори вище/нижче); інтегрований RES-13 e08262c, 828 компонентних PASS у 14 модулях ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47397082209/job/145265371029)); інференс цього кандидата NOT_RUN | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | `8023c99` | Точний текст, навігація, SAPI/Piper, вимова | Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS; #2022 17 classifier startup + 55 ranking PASS; #2052 реальний Microsoft David Desktop en-US, 59988 PCM-кадрів/24 кГц, 32 native checks ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47375368491/job/145188913640)); окремий LangID probe FAIL через cp1252 stdout ([job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47387009811/job/145229918284)), результат класифікації не верифіковано | OPEN — SAPI4 and broader SAPI5 qualification, language classifier real rerun, actual NVDA/listening |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | `8023c99` | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS; коротка двомовна сцена OmniVoice PASS, довга baseline CPU FAIL / AVX2 PASS; #2078 Windows production 32, integrity 10, chapter metadata 559, audio CLI 6, synthetic Studio 16 PASS | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | `8023c99` | Запис, DSP, мікшер, LUFS/true peak | Capture settlement 64, publication close 8 PASS; #2038 actual Piper Studio and native wx EN/UK PASS; #2066 native wx player suite 245 checks, includes pause/resume; actual device NOT_RUN | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | `8023c99` | Локальна музика, MIDI/нейронні рушії, кеш | MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | `8023c99` | Локальний типізований план, згода, спільні production services | Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS; Qwen/Piper actual 858 source + 10 runtime stages at run 47280719729 | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | `8023c99` | ASR, таймкоди, WER/DER, мови та мовці | Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained; numeric guard 26 PASS at #1853 exact donor; #2037 historical real NeMo short speaker missed (3/4), DER 22.790% full attention; independent quality OPEN | OPEN — acoustic WER/DER across materials, short/overlapping speakers and supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | `8023c99` | Відтворення, навігація кадрами, черга, конвертація | Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS; #2066 exact 93bea28, Windows 4669 / 79 modules, Linux 1173 / 32; native 245 PASS including pause/resume, nine native receipts PASS ([run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47386338547)) | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | `8023c99` | UA↔EN, терміни, оригінал, відновлення | Loopback 19, observer/schema 224, wire response 48 PASS; #1974 222 literal + 21 local HTTP cases PASS per OS; exact donor b038ef0 | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | `8023c99` | Змішані документи, OCR, точні джерела | Mixed corpus 1, TSV authority 13, gold metadata 37 PASS at merged d3acde0; separate #1845 exact OCR qualification: page coverage 42 PASS; native glyph FAIL persists; українська balanced 108/108 glyphs on pages, lines FAIL; словацька pages 84/108 (run 47282177601); #2078 Windows DOCX root 4 and text paths 10 PASS; mixed corpus 1 and EPUB import 13 PASS; #2076→#2089 exact EPUB extractor/navigation donor: 21 baseline FAIL / 101 PASS → 122 PASS, all three blobs identical on c7d0904 ([primary job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47388237689/job/145234275699)) | OPEN — verified glyph-capable model and large corpus; fresh integrated EPUB suite |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | `8023c99` | Ізоляція, дублікати, масштаб і відновлення | Retained assets 51, mixed corpus 1, gold metadata 37 PASS; #2078 mixed corpus 1, archive directory import 1, pending backup 62 PASS | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | `8023c99` | Лексичний, семантичний, міжмовний пошук | Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS; frozen exact-edition holdout 20 PASS at #1853 exact donor; #2078 academic workflow suites 6+4 and research workflow 5 PASS (source route, not native installed evidence) | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | `8023c99` | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Gold metadata 37, revision snapshot 6, Word transport 29 PASS; #2078 printed label 20, finish label 17, saved evidence read bounds 8 PASS | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | `8023c99` | Згода, ключі, бюджет, без повторного списання | HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | `8023c99` | Save All, crash/ENOSPC, restore, без replay | Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS on exact #1879 donor; #2078 SQLite transaction owners 12 + migration owners 18 per OS, project restore close 28 and pending backup 62 Windows PASS | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | `8023c99` | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure; #1949 native UIA/MSAA names 100/100 each, NVDA NOT_RUN (run 47306706669); #2066 native wx 245 checks PASS, actual keyboard/NVDA NOT_RUN; RES-13 modal-lifetime 828 component PASS, physical UIA/MSAA/NVDA NOT_RUN | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | `8023c99` | Підпис, SBOM, права, update/rollback | Wheel license 507, update metadata 26, delivery admission 57 PASS; local TLS/TUF 24 PASS at #1853 exact donor; trust-file 44 PASS at #1850 exact donor; #2078 local TLS/TUF 24 PASS per OS; production signing/installed rollback NOT_RUN | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | `8023c99` | 135 catalog identities, declaration separate from execution | Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

### Каталог мов — незалежні категорії

| Мовна можливість | Заявлена підтримка | Фактичний доказ |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu 18 source PASS; UIA/MSAA 100/100 each at #1949; actual NVDA NOT_RUN; #2066 native wx controls, actual NVDA NOT_RUN |
| TTS | Встановлений локальний рушій | #1821 actual public Piper route PASS, listening NOT_RUN; #2052 real SAPI5 Microsoft David Desktop en-US 59988 frames at 24 kHz; actual LangID probe FAIL (stdout cp1252), no classifier verdict |
| Клонування | Один дозволений профіль для доступних мов | OmniVoice source contracts; 646 declared IDs, not tested languages; actual short en/uk synthetic reference PASS, extended baseline CPU FAIL / AVX2 PASS |
| Вимова | Engine/dictionary-specific | Normalization 228 and Piper stress 200 source PASS; utterance 30 PASS at #1853; listening NOT_RUN |
| OCR | Мови встановлених моделей | Native stock Tesseract glyph FAIL; adapted UK pages 108/108, lines FAIL; SK pages 84/108; page coverage 42 PASS at #1853; #1883 trainer pilot not accepted; #2033 real UK/SK region 6 PASS, prefix guard 35 PASS; #2078 DOCX text/root 14 PASS Windows are not OCR language-quality evidence |
| ASR | Мови встановленої моделі | Historical mixed timing PASS; numeric guard 26 PASS at #1853; quality OPEN; #2037 NeMo missed fourth speaker on historical holdout; no additional language quality claim |
| Переклад | Локальний рушій і мовна пара | Source loopback/observer PASS; #1974 222 literal + 21 local HTTP per OS PASS; linguistic quality OPEN |
| Пошук | Лексичний та локальний семантичний | Retrieval metrics 35, model-free 31 PASS; exact-edition holdout 20 PASS at #1853; independent relevance OPEN |

### Два наскрізні маршрути

| Маршрут | Окремі виконані перевірки #2078 Windows | Ще потрібно |
|---|---|---|
| Документ → бібліотека → пошук → цитата | Academic workflow 6+4, research workflow 5, mixed corpus 1, saved evidence 8, printed label 20, finish label 17 PASS; separate #2076 donor EPUB body/TOC 122 PASS, not this route's assembled PASS | Єдиний assembled native маршрут на receiver, точний цитатний вихід і незалежне NVDA приймання |
| Сценарій → голоси → дублі → сцена → експорт → відновлення | Production 32, integrity 10, chapter metadata 559, audio CLI 6, synthetic Studio 16, restore close 28 PASS; окремий actual OmniVoice AVX2 donor | Єдиний manual keyboard маршрут на receiver з дозволеним локальним профілем, експортом, реальним restore і слуховою оцінкою |

Історія доказів збережена без видалень нижче.

## 04.12.2026 — умовний checkout, маршрути CI та цілісність EPUB

**DONE — isolated fixed-format source-contract regression**, base `c7d090434fb1dda278011a0fbfef613238cbedd2`: eight false checkout admissions per OS (conditional skip, ignored error, alternate repository/path, mutable ref, named second checkout, token override and sparse checkout). Three further omissions in PR path filters allowed validator-only changes to bypass the workflow. Exact old checkout and path assertions projected onto synthetic fixtures; actual local pytest before: 19 FAIL / 19 PASS; after: 38 PASS, 0 FAIL. The production assertion now restricts checkout to a single pinned action with exact ref and credential policy; the workflow PR paths include both receipt scripts and RES-15 regression modules. Fixed-format text contract, not a general YAML parser or live scheduler proof. No permissions expanded. Full repository pytest and current-tree CI NOT_RUN at publication.

**DONE — independently verified EPUB donor and selection contract.** [#2089](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2089) integrated; [#2076 primary job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47388237689/job/145234275699) ran the same ordered/navigation fixtures against baseline and candidate: 21 FAIL / 101 PASS → 122 PASS, zero reported skips. Three source/test blob SHAs on c7d0904 equal donor d5fc82d exactly: `caad93aa285d10ad7edc801cacf27f2258224099`, `74bc5e38411e52202c4bed7146a29de388e6e4b9`, `80ca2d482651fe974a2ad6777e91d21a2433d8cf`. Two already-merged modules absent from both strict integrated source jobs are now selected once per OS, without loopback or new dependencies. This is static admission on the new candidate; no fresh receiver execution yet. All 18 final product gates and eight language qualification categories remain OPEN. Native NVDA, independent hearing, signed installation/rollback and complete assembled routes remain NOT_RUN here.



## 04.12.2026 — #2057 інтегровано; точний checkout та цілісність DOCX/SQLite

**DONE — independently audited exact #2057** `f0db39dacdf532add9240c0432149d0593ed7a9a` [run 47376092520](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47376092520): Windows job 145191452879, 259 unique strict module receipts / 13532 PASS; Linux job 145191453385, 59 / 2006 PASS. All 318 receipts parsed, no repeated module identities within either job; all failed/skipped/pytest_exit zero; exact checkout lines confirmed. Five newly required modules per OS: classifier 17, snapshot owners 34, library stage 33, director operation receipt 14, graph owners 48 = 146. [Review evidence](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2057#issuecomment-7418965108). GitHub merge `5eb37d861db0d5e18ebba4e92d0e4e00fed5ec8c` retains first parent `85e8468b1bb09e0b15eab222fc4f17e8b605364a` and 31 intervening commits; all three integrated blob SHAs equal the accepted donor. No inherited receiver PASS.

**DONE — exact checkout assertion regression, isolated Python projection.** `test_exact_source_pr_admission` previously accepted the expected ref anywhere in a job, including comments or an unrelated step, and ignored credential persistence and repeated checkout. Synthetic exact checkout-step fixtures on both OS: 14 FAIL / 4 PASS before, 18 PASS after; 16 deliberately corrupted inputs rejected after patch. The source contract now requires exactly one checkout step and unique exact ref and persist-credentials inputs in its own with block. This is a fixed-format static source contract, not a general YAML parser or live scheduler test. Two merged SQLite transaction/migration owner modules now required in both strict jobs; two merged DOCX text/root coverage modules required on Windows with existing pinned python-docx, not added to Linux because its current dependency preparation does not explicitly pin python-docx. Six absent selections → six unique offline selections, no new dependencies. Full candidate repository pytest and CI NOT_RUN at creation. All 18 final product gates and eight language qualification categories remain OPEN. Native NVDA, listening, physical input/output, real model quality, signed release, distribution rights and rollback NOT_RUN here.

## 04.12.2026 — #2030 інтегровано; відновлення, класифікатор та режисер

**DONE — independently audited final required PR jobs** [47355000034](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47355000034), exact candidate `f874b77a38e8ccd103e31dcaad225ab7c5a95a7d`: Windows 254 distinct strict module receipts / 13386 PASS; Linux 54 / 1860 PASS. Both exact tested SHA; failed/skipped/pytest_exit zero, no repeated module identities. Windows includes 17 admission, 14 pending SQLite close and 16 director provenance checks; Linux separate direct receipt gate 163 PASS, not summed. GitHub merge `d64177335fa90227e3297fdf235972756175802a` confirmed; exact three donor blobs retained. Thirty receiver commits since #2030 base retained; no overlapping files. Receiver at new freeze `b4fcf28a42f6fb2a465d96f5ed9ecb7e5b0fdb52` additionally retains direct director operation receipt integration. No current-source PASS inherited.

**DONE — separate independent audits of integrated lanes.** #2038 exact `a6b0103e84a4995ef2ade2fdfb544557f0ee7ce9` [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47365295482/job/145153348557): 84 distinct module receipts / 5239 PASS, zero failure/skip/exit; actual Piper Studio PASS and 36 native wx checks each EN/UK. Recording boundaries 26, reopening 144, scene boundary 84 and positioned EOF 432 included; actual NVDA, physical devices and listening NOT_RUN. #2022 exact `a6f2ac86b59a9efc8c02bfe36953e94ea049825a` [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47353651296/job/145112340949): 67 distinct module receipts / 2712 PASS, including 55 language ranking and 17 classifier startup/retry; zero failure/skip/exit. Injected classifier cases are not actual LangID quality.

Additional evidence supersedes the earlier extended-scene failure only for the verified AVX2 configuration: [extended AVX2 job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47334468596/job/145046187198) actually produced 1789440 frames in 1221.969 seconds, with PASS for local bilingual synthesis/selective render; synthetic English reference, en/uk only, listening/NVDA NOT_RUN. Prior baseline CPU timeout remains historical FAIL. [OCR job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47364343777/job/145149959052) 31 regional + 35 language + 6 real UK/SK region cases PASS; not full glyph/line qualification. Real NeMo first-half holdout [47354549254](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47354549254) remains a quality limitation: fourth short-turn speaker not qualified; workflow success is not a DER quality verdict.

**DONE — source-selection contract, static replay only.** Added five already-integrated, offline portable regression modules to both required source jobs: LangID startup/retry, SQLite snapshot owner cleanup, V5 graph reader cleanup, library stage owner cleanup, director submitted-operation identity. Exact fetched workflow: 10 missing selections before, 10 present exactly once after; four deliberate omission, duplication, commented command and loopback-expansion mutations rejected. Existing `test_current_integrated_route_selection` now requires all five on both OS; full pytest and source CI on the candidate NOT_RUN at publication. No model/dependency/runtime or final packaging changes. All 18 final requirements and eight separate language categories remain OPEN. The current table below retains historical evidence with the above exact-donor supplements; no source, native, acoustic or rights verdict is transferred to a different SHA. Final compile/install, actual NVDA, listening, physical input/output, signed package and rollback NOT_RUN.


## 04.12.2026 — #2010 інтегровано; відновлення SQLite та provenance локального режисера

**DONE — independently audited exact #2010** `b2ddd8f85bfda614e782ecdff2039a2d6d7b3c3a`: [source 47343558124](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47343558124) Windows 250 unique strict module receipts / 13204 PASS, Linux 52 / 1830 PASS; [audio 47343558058](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47343558058) 10 / 369 PASS per OS; [documents 47343558142](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47343558142) 6 / 427 PASS per OS. [Required PR run 47343571737](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47343571737) repeats 250/52 and identical counts. All eight jobs success; 636 receipts (repeats not unique product cases), no duplicates within any job, failed/skipped/pytest_exit zero. New import 12, isolated pronunciation 42 and diarization phase 53 per OS. [Review evidence](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2010#issuecomment-7414362764). GitHub merge `4045956bf8d6d9e201c3552f27a297e9d3e229aa` retains 46 intervening receiver commits and exact three donor blobs. No inherited full-tree PASS.

**DONE — reproduced six false admissions in three older workflow assertions:** each accepted a commented-out selector on Windows and Linux. Exact-function projection on synthetic workflow text, actual pytest: baseline 6 FAIL / 6 PASS, patched 12 PASS. All six deliberate mutations of exact fetched workflow text also rejected by static active-line check. Reuse existing strict command helper for both old cross-module gates; self-admission recognizes only active strict or existing Linux direct JUnit invocation. Full repository pytest NOT_RUN locally (DNS). Add two already-integrated source regressions to both strict jobs: actual SQLite close/cancel on synthetic databases and director cwd import provenance via local Git/CPython. Four absent selections before, four present exactly once after, no network expansion; full candidate CI NOT_RUN at publication. #2013 reported 16 isolated Linux provenance PASS; current shared-tree execution still required. Receiver `fb2dd3a6b056e3e820ac829fc43c9e3308fda571` preserves four additional RES-02 commits; no overlapping files. No runtime/model/dependency/signing changes. All 18 final product gates and eight language qualification dimensions remain OPEN. NVDA speech, independent hearing, final artifact/signature and rollback NOT_RUN.

## 04.12.2026 — #1994 інтегровано; регресії імпорту, вимови та фаз ASR

**DONE — independently audited exact #1994** `240e742fa81e17fdce398d7f88aba50dc2e079f7`: [source 47333970571](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47333970571) Windows 249 unique strict module receipts / 13186 PASS, Linux 49 / 1723 PASS; [audio 47333970641](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47333970641) 10 / 369 PASS per OS; [documents 47333970668](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47333970668) 6 / 427 PASS per OS. All failed/skipped/pytest_exit=0 and exact checkout verified (330 receipts across six jobs). [Required PR run 47334016495](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47334016495) independently repeats 298 receipts, identical counts; not additional unique tests. New PCM 48, restore close 28, citation label integrity 17, visible printed labels 20, pending backup 62 per OS, plus Windows recording 41 and AVX2 guard 40; workflow admission 10. Command `python -B scripts/ci_check.py --jobs 2 [explicit selectors]`. [Review evidence](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1994#issuecomment-7412772898). GitHub merge `dda7b66543db8412b3626c132be7a9c9ff17269f` retains 20 intervening commits from first parent `f21398ef10cf0afc73bb16987d98c12dd520d0c5`; all 3 changed Git blobs match the accepted donor exactly. No current shared-tree PASS inherited.

**DONE — separate independent evidence audit of newly integrated lanes:**

- #1995 import bounded duplicate inventory, donor `8c4774b6a66d5c0f1d45147b43b385354be93050`, [source job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47334174690/job/145045174103): 26 receipts / 744 PASS, including 12 legacy/paged inventory tests, no failures or skips. This establishes bounded preflight/source authority, not OCR quality.
- #1996 complete master and four dry stems reopening, donor `2957af296bebd34b43970926941879eb307da8f3`, [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47334166528/job/145045146908): 82 receipts / 5204 PASS, including 10 PCM reopen tests, seven sample rates in the new scene cases, no failures/skips. Actual PCM and synthetic device; physical listening/output not qualified.
- #2001 unmatched NUL-producing pronunciation templates, donor `f3386af92ec39fd0ab34509b316be6a2da376d2a`, [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47334753733/job/145047182778): 66 receipts / 2695 PASS, including 42 actual isolated worker wire cases, 0 FAIL/SKIP. Not a real linguistic or NVDA speech qualification.
- #1993 speaker detection phase projection, donor `bf12143fd00218ecea85a084c53ca6563fd4326a`, [native Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47333831154/job/145043998859): 185 actual native checks, including four explicit phase checks in EN/UK. Source jobs [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47333831154/job/145043999233) 1128 PASS / 17 SKIP, [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47333831154/job/145043999293) 1144 PASS / 1 SKIP. Native fixture was installed package for that donor only; synthetic operations, inference and NVDA NOT_RUN. These results have their own scope; no cross-OS totals.

Current exact receiver `dda7b66543db8412b3626c132be7a9c9ff17269f` omits three now-integrated portable regressions from both mandatory source jobs: bounded duplicate import inventory, actual pronunciation subprocess, accessible speaker progress lifecycle. Added exactly one offline selection per OS per module (six omissions before, six required selections after); existing native and loopback selectors preserved. The route admission parser now ignores commented-out commands. Static check over complete before/after workflow: 6 absent → 6 present, four mutations (omission, duplicate, loopback expansion, commented command) rejected; pytest and current-source qualification NOT_RUN at publication. No dependency pins, runtime/model algorithms, final build/install, permissions or network allowance changed. All 18 final product gates and eight language qualification dimensions remain OPEN. Physical audio, actual NVDA, final signing, rollback and real linguistic/model quality require separate evidence.

## 04.12.2026 — #1979 інтегровано; поточні наскрізні регресії

**DONE — independently audited both jobs of [run 47324785402](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47324785402)** at exact candidate `0ebf2f468a014b57301cfbf7e3469275725ac82f`. Windows [job 145013030762](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47324785402/job/145013030762): 242 distinct strict module receipts / 12888 PASS. Linux [job 145013030356](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47324785402/job/145013030356): 44 distinct receipts / 1536 PASS. All receipt failed/skipped/pytest_exit values 0; exact checkout confirmed in both logs; no duplicate selector inside either job. Command: `python -B scripts/ci_check.py --jobs 2 [explicit selectors]`, with independently restricted synthetic loopback steps. No sum across OS or claim of current installed-product qualification.

GitHub confirms #1979 MERGED at `2d06643f27cc4c458d4c8af1ed8bd68a1b80612e`; integrated matrix blob `f0d1c2bf9fa6aaeda5d5af51fe9dfd14dfa00ccc` exactly matches accepted donor. All 31 receiver commits beyond common ancestor were retained, only 63 lines of the matrix added in the merge. #1964 closed after verifying its complete matrix content after the title is preserved verbatim as the integrated matrix suffix.

Receiver for new source gate: `55039e8bddb69cbb3b109524a4e8852aeab69ff8`. Existing strict integrated gate omitted seven now-present module selectors relevant to the two required cross-module routes. Five portable modules: exact PCM partition intent, Studio ZIP restore close/retry, PDF label integrity, visible multilingual printed labels, actual pending import backup/resume. Two Windows-only selectors: actual synthetic FFmpeg recording→Studio→backup→restore, and opt-in OmniVoice AVX2 pre-load guard (synthetic source qualification, not actual inference). The existing network policy and selectors retained verbatim; new steps are offline and preserve failure propagation, source-only, no final application installation. Static checks over exact workflow text: 12 missing required selections before, 14/14 platform selection assertions after, 4/4 deliberate omission/duplication/loopback/platform mutations rejected. New pytest workflow contract and source executions NOT_RUN at publication; full local checkout remains unavailable (GitHub DNS failure). All 18 final product gates and eight language qualification dimensions retain OPEN status; current receiver is not an inherited PASS. Physical capture, real timbre/listening, actual NVDA speech, final signing, installation and rollback remain NOT_RUN here.

## 04.12.2026 — актуальний зріз 18 напрямів та незалежне приймання #1964/#1974

**DONE — independently audited exact #1964 candidate** `db81a83a5045efd7a0f0b20524d6ee01fe9bc07d`. [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47315590761/job/144981671089): 242 distinct strict module receipts, 12798 PASS. [Linux job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47315590761/job/144981671571): 44 distinct receipts, 1446 PASS; separate direct JUnit gate 154 PASS, not summed. Both jobs exact checkout verified, all failures/skips/exit codes zero. Windows includes 25 outer receipt, 16 nested outcome and 81 registered profile tests. Commands: `python -B scripts/ci_check.py --jobs 2 [explicit required selectors]`. The prior donor's 369 recovery and 427 document cases per OS are historical, not new execution for #1964.

**DONE — independent audit #1974** `b038ef05db1d08dfd7dfe9ee1a213b7848336647`, GitHub confirms merge `46ce0629059e2d20ea540fd05fafd2c8074cc831`. [Source](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47318695736): 11 unique strict modules / 646 PASS per OS (222 autolink cases included). [Local HTTP](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47318695882): 21 PASS per OS, all failures/skips/exit zero, exact checkout verified in all four logs. Real local HTTP contract, not model inference or linguistic certification. No paid request. 310 strict receipts audited across six jobs this run; repeats not unique product cases.

Receiver `9398638c93c42a262ec7fc9a33819135842dc966` retains 23 commits and 18 changed paths beyond #1964 base; none changes the matrix. #1964 reports nonmergeable; its entire historical matrix tail is identical to receiver and its 17-line evidence insertion is retained verbatim below. No production code change. Current receiver/candidate CI NOT_RUN at creation. All 18 final product gates OPEN. The current snapshot is authoritative for status; the historical tables below are retained as evidence, not alternative current verdicts.

### Поточна матриця — receiver `b4fcf28a42f6fb2a465d96f5ed9ecb7e5b0fdb52`; історична база доказів рядків `9398638c93c42a262ec7fc9a33819135842dc966`

All rows retain historical exact-donor evidence (d3acde0 unless otherwise stated); new source acceptance is bounded to the respective checked SHA. No transfer of native or quality verdict to receiver.

| № | Модуль / звичайний вхід | Критерій | Перевірений доказ | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений референс, один профіль і різні мови, стабільна ідентичність | OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS; реальний короткий en/uk OmniVoice CPU/AVX2 PASS; довга baseline CPU FAIL, окрема довга AVX2 PASS (точні донори вище/нижче) | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | Точний текст, навігація, SAPI/Piper, вимова | Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS; #2022 17 classifier startup + 55 ranking PASS | OPEN — real native SAPI4/5, current TTS and hearing |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS; коротка двомовна сцена OmniVoice PASS, довга baseline CPU FAIL / AVX2 PASS | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | Запис, DSP, мікшер, LUFS/true peak | Capture settlement 64, publication close 8 PASS; #2038 actual Piper Studio and native wx EN/UK PASS | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | Локальна музика, MIDI/нейронні рушії, кеш | MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Локальний типізований план, згода, спільні production services | Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS; Qwen/Piper actual 858 source + 10 runtime stages at run 47280719729 | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | ASR, таймкоди, WER/DER, мови та мовці | Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained; numeric guard 26 PASS at #1853 exact donor | OPEN — noise/clean tradeoff, diarization/DER, supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | Відтворення, навігація кадрами, черга, конвертація | Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, терміни, оригінал, відновлення | Loopback 19, observer/schema 224, wire response 48 PASS; #1974 222 literal + 21 local HTTP cases PASS per OS; exact donor b038ef0 | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані документи, OCR, точні джерела | Mixed corpus 1, TSV authority 13, gold metadata 37 PASS at merged d3acde0; separate #1845 exact OCR qualification: page coverage 42 PASS; native glyph FAIL persists; українська balanced 108/108 glyphs on pages, lines FAIL; словацька pages 84/108 (run 47282177601) | OPEN — verified glyph-capable model and large corpus |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | Ізоляція, дублікати, масштаб і відновлення | Retained assets 51, mixed corpus 1, gold metadata 37 PASS | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | Лексичний, семантичний, міжмовний пошук | Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS; frozen exact-edition holdout 20 PASS at #1853 exact donor | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Gold metadata 37, revision snapshot 6, Word transport 29 PASS | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, бюджет, без повторного списання | HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | Save All, crash/ENOSPC, restore, без replay | Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS on exact #1879 donor | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure; #1949 native UIA/MSAA names 100/100 each, NVDA NOT_RUN (run 47306706669) | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, SBOM, права, update/rollback | Wheel license 507, update metadata 26, delivery admission 57 PASS; local TLS/TUF 24 PASS at #1853 exact donor; trust-file 44 PASS at #1850 exact donor | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 catalog identities, declaration separate from execution | Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

| Мовна можливість | Заявлена підтримка | Фактичний доказ |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu 18 source PASS; UIA/MSAA 100/100 each at #1949; actual NVDA NOT_RUN |
| TTS | Встановлений локальний рушій | #1821 actual public Piper route PASS, listening NOT_RUN |
| Клонування | Один дозволений профіль для доступних мов | OmniVoice source contracts; 646 declared IDs, not tested languages; actual short en/uk synthetic reference PASS, extended baseline CPU FAIL / AVX2 PASS |
| Вимова | Engine/dictionary-specific | Normalization 228 and Piper stress 200 source PASS; utterance 30 PASS at #1853; listening NOT_RUN |
| OCR | Мови встановлених моделей | Native stock Tesseract glyph FAIL; adapted UK pages 108/108, lines FAIL; SK pages 84/108; page coverage 42 PASS at #1853; #1883 trainer pilot not accepted; #2033 real UK/SK region 6 PASS, prefix guard 35 PASS |
| ASR | Мови встановленої моделі | Historical mixed timing PASS; numeric guard 26 PASS at #1853; quality OPEN |
| Переклад | Локальний рушій і мовна пара | Source loopback/observer PASS; #1974 222 literal + 21 local HTTP per OS PASS; linguistic quality OPEN |
| Пошук | Лексичний та локальний семантичний | Retrieval metrics 35, model-free 31 PASS; exact-edition holdout 20 PASS at #1853; independent relevance OPEN |

Next: exact receiver source and both synthetic integration routes; current real voice/translation/OCR quality; actual NVDA speech, signed release and rollback. Final application compilation/installation NOT_RUN by owner instruction.

## 04.12.2026 — прийнятий зовнішній JUnit та незалежна перевірка реальної двомовної сцени

**DONE — #1957 merged:** source candidate `67c2089bcf58a2eefa49afba67071100f53a60cc`, merge/receiver `29a6efce04105f6548e97a38219657631d7f56fb`. [Independent audit](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1957#issuecomment-7408603426). All three merged blob identities equal the qualified donor; 11 receiver commits and six disjoint paths since original base retained. Exact source on receiver NOT_RUN (push workflow lookup returned no runs at review).

| Exact donor source checks | Windows suites / PASS | Linux suites / PASS |
|---|---:|---:|
| [Platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47308787788) | 242 / 12798 | 44 / 1446 |
| [Audio and recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47308787735) | 10 / 369 | 10 / 369 |
| [Documents and citations](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47308787776) | 6 / 427 | 6 / 427 |

318 strict module receipts, unique selectors within each job, all failed=skipped=pytest_exit=0. Windows outer receipt regression 25 PASS included in platform count. Linux additional direct receipt gate 154 PASS including outer receipt tests; not summed with strict modules. Commands `python -B scripts/ci_check.py --jobs 2 [explicit required suites]`; Linux also `python -B scripts/res15_check_junit.py --pytest --noconftest -q [seven receipt test files] --junitxml=res15-linux-results/receipt-gate.xml` and direct receipt validation. No product build/install.

**DONE — independent audit of three actual Windows OmniVoice scene runs; mixed outcomes, no release promotion.** All three used `scripts/res01_omnivoice_acceptance.py`, synthetic monolingual English reference, en/uk synthesis, personal noncommercial profile and pinned FFmpeg. Short baseline CPU [run 47297847897/job 144921719310](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47297847897/job/144921719310) at `4124505dc5f566b19a35ab11c7037d274e64629d`: actual synthesis/selective render PASS, artifact 15823927323. Extended baseline CPU [run 47307412564/job 144953827543](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47307412564/job/144953827543) at `66a6365062d740549128931836fd8b6e0699fc4c`: FAIL, exit 1, local engine per-segment timeout in production cached synthesis (production.py line 1455 in stack), artifact 15829166840; unchanged 600-second segment budget. AVX2 short scene [run 47308441874/job 144957317690](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47308441874/job/144957317690) at `6894e6e9463df7f0032cadc5dc08ddc10e464f9c`: actual synthesis/selective render PASS, artifact 15828302214. The respective synthesis step wall-clock intervals from logs were approximately 23m25s and 3m48s for the two short runs; different runners and revisions, not a controlled benchmark. Artifacts listed from actual upload logs, ZIP contents not independently downloaded in this audit. #1955 candidate source qualification/merge belongs to RES-01; diagnostic PRs #1933/#1953/#1956 must not merge. No timeout or security relaxation.

Evidence update for rows 1/3/6 and TTS/cloning dimensions: actual short bilingual synthetic inference PASS, extended baseline FAIL; current receiver inference, authorized human-reference timbre, independent listening, multilingual quality beyond en/uk, commercial rights and actual NVDA remain OPEN. The two synthetic integration route suites above PASS at exact donor, not a single assembled native end-to-end session. The 18 requirement rows and eight language dimensions below retain their exact historical bases, criteria, evidence and open actions. No final gate closed by these component results. Next: exact merged-source qualification, extended voice candidate and independent quality, actual native NVDA/signing/rollback.


## 04.12.2026 — приймання спільного коду та зовнішній JUnit gate

Receiver `807f67025669ebc68d5aa7115e01e141437401cb`. GitHub confirms #1896 and #1921 merged (merge commits 8a7ba91d794674b846428919ab1ff88001f90713 and d9b612f62be193db0700ae51bd3304ced72b4680). #99 merged to canonical, #152/#173/#199–202 still open against canonical; untouched. Exact push workflow search returned no runs for d9b612f and receiver 807f670; this is NOT_RUN, not PASS. The existing qualification branch trigger will exercise the new composition. Historical 18-row and eight-language tables below retain their exact prior SHA and evidence, not a current release verdict.

**DONE — isolated outer receipt defect.** Reuse the direct gate's case identity contract in `scripts/ci_check.py::run_suite`: reject missing/blank names and duplicate (classname, name) across the entire XML receipt, preserve valid parameters, separate classes, separate suites and pytest 9 subtest counts. Native owner/cleanup and child admission unchanged. Generated real pytest XML then mutated only the receipt, with the native process wrapper replaced by the existing isolated test boundary. Baseline 20 PASS / 5 FAIL, corrected 25 PASS / 0 FAIL (10 added regression cases including 5 positive controls). Existing test module is selected on both OS; no change to the workflow trigger or selectors.

Command from product root: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -q --noconftest -p no:cacheprovider tests/packaging/test_res15_runner_receipt_structure.py`. Full checkout DNS unavailable; only exact run_suite fragment and test module executed on Linux. Exact fragment FNV-1a64 before 8ccee27c6c623008, after ade36c3f933bbe8 (trimmed trailing whitespace); current full module, Windows, integrated routes and all final gates NOT_RUN on this receiver. No final application build or install. Both synthetic integration routes retain historical exact-donor evidence; final native keyboard, real authorized professional cloning, listening, NVDA speech, signed delivery and rollback remain OPEN.

## 04.12.2026 — консолідація прийнятих #1853, #1862 і #1879

**DONE — independently audited exact PR-event and push evidence.** Ten job logs, 874 strict receipts, each selector unique within its job, failed=skipped=pytest_exit=0. Exact checkout refs verified. Repeated jobs and OS cases are not unique product tests.

| Exact source | Windows suites / PASS | Linux suites / PASS | FAIL / SKIP |
|---|---:|---:|---:|
| [#1853 PR event](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259976990) `57cc7d8c6b5d0d1282c199a98c1096dfc8961633` | 240 / 12480 | 43 / 1298 | 0 / 0 |
| [#1862 PR event](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47266406737) `e735d13c1a1d71cd3519599b220fc9453c0199e9` | 242 / 12607 | 44 / 1342 | 0 / 0 |
| [#1879 push](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47273900240) `42fb7609a155d21a55cbd4bdb6236b2958c4f3b1` | 235 / 12354 | 38 / 1156 | 0 / 0 |
| [#1879 recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47273900302) | 10 / 369 | 10 / 369 | 0 / 0 |
| [#1879 document/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47273900365) | 6 / 427 | 6 / 427 | 0 / 0 |

#1879 exact Windows test_res15_unique_selection.py: 20 PASS, versus 10 on #1862. The #1879 selector count is lower because it does not contain #1862's workflow additions; success on either donor alone is insufficient to qualify their combination.

**Receiver `2a4911ecbef60695d857eebbb4c313de8f9eda8d`:** 35 commits beyond #1862 base and 19 beyond #1879 base (31/15 at e88479c, then four independent commits changing only RES-14 workflow and audio_studio.py/playback controls tests). All five preimages equal e88479c receiver and none changed in these four commits. Reuse four exact accepted donor blobs, retain the complete #1862 matrix history and prepend this entry. No runtime product algorithm, private data, canonical ref or distribution change. #1853/#1862/#1879 remain open until exact new composition is accepted. #99 merged to canonical; #152/#173/#199–202 open against canonical and untouched.

### Актуальна матриця 18 напрямів

Базовий SHA для кожного рядка — `2a4911ecbef60695d857eebbb4c313de8f9eda8d`. Evidence is historical exact donor evidence (d3acde0 unless otherwise stated); receiver and candidate final verdict NOT_RUN. All 18 final product gates remain OPEN.

| № | Модуль / звичайний вхід | Критерій | Перевірений доказ | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений референс, один профіль і різні мови, стабільна ідентичність | OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | Точний текст, навігація, SAPI/Piper, вимова | Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS | OPEN — real native SAPI4/5, current TTS and hearing |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | Запис, DSP, мікшер, LUFS/true peak | Capture settlement 64, publication close 8 PASS | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | Локальна музика, MIDI/нейронні рушії, кеш | MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Локальний типізований план, згода, спільні production services | Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | ASR, таймкоди, WER/DER, мови та мовці | Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained; numeric guard 26 PASS at #1853 exact donor | OPEN — noise/clean tradeoff, diarization/DER, supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | Відтворення, навігація кадрами, черга, конвертація | Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, терміни, оригінал, відновлення | Loopback 19, observer/schema 224, wire response 48 PASS | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані документи, OCR, точні джерела | Mixed corpus 1, TSV authority 13, gold metadata 37 PASS at merged d3acde0; separate #1845 exact OCR qualification: page coverage 42 PASS; native glyph FAIL persists | OPEN — verified glyph-capable model and large corpus |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | Ізоляція, дублікати, масштаб і відновлення | Retained assets 51, mixed corpus 1, gold metadata 37 PASS | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | Лексичний, семантичний, міжмовний пошук | Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS; frozen exact-edition holdout 20 PASS at #1853 exact donor | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Gold metadata 37, revision snapshot 6, Word transport 29 PASS | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, бюджет, без повторного списання | HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | Save All, crash/ENOSPC, restore, без replay | Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS on exact #1879 donor | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, SBOM, права, update/rollback | Wheel license 507, update metadata 26, delivery admission 57 PASS; local TLS/TUF 24 PASS at #1853 exact donor; trust-file 44 PASS at #1850 exact donor | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 catalog identities, declaration separate from execution | Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

| Мовна можливість | Заявлена підтримка | Фактичний доказ |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu 18 source PASS; actual NVDA NOT_RUN |
| TTS | Встановлений локальний рушій | #1821 actual public Piper route PASS, listening NOT_RUN |
| Клонування | Один дозволений профіль для доступних мов | OmniVoice source contracts; 646 declared IDs, not tested languages |
| Вимова | Engine/dictionary-specific | Normalization 228 and Piper stress 200 source PASS; utterance 30 PASS at #1853; listening NOT_RUN |
| OCR | Мови встановлених моделей | Native Tesseract glyph FAIL; page coverage 42 PASS at #1853; #1883 trainer pilot not accepted |
| ASR | Мови встановленої моделі | Historical mixed timing PASS; numeric guard 26 PASS at #1853; quality OPEN |
| Переклад | Локальний рушій і мовна пара | Source loopback/observer PASS; linguistic quality OPEN |
| Пошук | Лексичний та локальний семантичний | Retrieval metrics 35, model-free 31 PASS; exact-edition holdout 20 PASS at #1853; independent relevance OPEN |

Commands: python -B scripts/ci_check.py --jobs 2 [explicit required suites]; separate TLS suite uses --allow-loopback only. Both requested synthetic routes passed on exact #1879 donor (369 recovery and 427 documents per OS); no single native end-to-end session, real authorized professional cloning, human listening, actual NVDA, installed signed release or rollback is established. New composition requires 242 Windows / 44 Linux strict receipts plus route jobs. Final app build/install NOT_RUN by owner instruction. Next: exact composite CI; native/model quality; Windows/NVDA/signing/rollback.


## 04.12.2026 — приймання #1853 та актуальний receiver 5e09896

**DONE — independently audited six completed push jobs at exact donor `57cc7d8c6b5d0d1282c199a98c1096dfc8961633` (#1853).** 315 strict receipts, unique in each job, all failed=skipped=pytest_exit=0. Separate repeated suites and operating systems are not summed as unique cases.

| Exact donor source | Suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259947734/job/144796641160) | 240 | 12480 | 0 | 0 |
| [Linux platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259947734/job/144796641449) | 43 | 1298 | 0 | 0 |
| [Windows recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259947684/job/144796641079) | 10 | 369 | 0 | 0 |
| [Linux recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259947684/job/144796641459) | 10 | 369 | 0 | 0 |
| [Windows documents](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259947771/job/144796641483) | 6 | 427 | 0 | 0 |
| [Linux documents](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259947771/job/144796641719) | 6 | 427 | 0 | 0 |

New donor suites: reader utterance 30 PASS, ASR numeric 26 PASS, exact edition holdout 20 PASS, OCR page coverage 42 PASS, actual synthetic local TLS/TUF 24 PASS on Windows; portable suites selected on both OS. These are source/contract tests, not listening, real model quality, installed update or actual NVDA. PR event [47259976990](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259976990) Linux SUCCESS and Windows IN_PROGRESS at review. #1853 remains draft/nonmergeable on the earlier base.

**DONE — independent review #1850:** exact donor `5df9d0ce30c07b3727c6e4117240380150be2e62` [run 47259385893](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259385893) verified checkout and actual `Trusted paths: 44 passed, 0 failed, 0 skipped.` on Windows and Linux. Current integrated receiver `5e09896fa044ea157ba17e35b5b7f01eb840e94c` preserves this change and 19 commits beyond #1853's base. No overlap with the three #1853 paths (verified exact blobs). Newly selected trusted-file module checks 240 UTF-16 limits, device/control/surrogate rejection and rejection before creating files/locks/directories. No private data.

**Current receiver patch** — retain all #1853 donor workflow lines and full historical matrix. Add trusted-file module to both jobs, plus current synthetic registered-profile handoff on Windows with existing pinned FFmpeg (Linux retention has no pinned FFmpeg setup). Both use ordinary strict runner, no loopback. Add two admission regression cases. Strict selection target 242 Windows / 44 Linux. Static selection verified; Python execution of new cases, new composition, and current registered-profile module NOT_RUN here. No production algorithms, model downloads, application build/install, or canonical branch changes.

All 18 product gates remain OPEN. The 18-row and 8-language-dimension table immediately below retains its historical exact base and evidence; the above new evidence updates rows 2, 7, 10, 12, 17 at donor 57cc7d8 and trust boundaries at donor 5df9d0c, without assigning a PASS to receiver 5e09896. Next: exact current source; model/native quality; final Windows/NVDA/signing/rollback.

## 04.12.2026 — незалежне приймання інтегрованого SHA; поточні наскрізні регресії

**DONE — actual integrated source, not a release:** exact checkout `d3acde01b91499e12bf56b1ded2cd6a56b9c4dc2`, [run 47252261495](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47252261495), both jobs completed SUCCESS. Independently parsed all 273 strict receipts, unique in each job, all failed=skipped=pytest_exit=0. Compared every (selector, passed, failed, skipped, exit) tuple against the accepted #1823 donor logs; 235/235 Windows and 38/38 Linux match exactly. Linux direct receipt gate additionally 118 PASS, not summed into strict suite counts. No summing overlapping OS cases.

| Exact merged source evidence | Suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47252261495/job/144770704829) | 235 | 12336 | 0 | 0 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47252261495/job/144770704605) | 38 | 1156 | 0 | 0 |

**DONE — obsolete RES-15 PRs closed as superseded, not directly merged:** #1804, #1792, #1772, #1754. At `9cfc53450dca31373792f74987962165574b9a39`, all original strict selector multiplicities retained; each old matrix body preserved verbatim in the current historical body; four workflow lines replaced only by the two corrected PR predicates and two additive receipt-admission commands. Applicable three repaired test blobs equal old candidates: assistant 4d338c4f01c67d4cca465669157622218404cd47, publication 8a0360b978a9a516ebc4604f6b1b3feea8f15701, retrieval 5d0a2e156ceb74240819373978083a375113eee4. Exact integrated Windows receipts: assistant 7, publication 35, retrieval 31 PASS. GitHub confirmed state=closed, merged=false for each superseded PR; #1823/#1840 merged. #99 merged to canonical, #152/#173/#199–202 open against canonical and untouched.

**DONE — independent review of #1845 OCR admission:** actual [run 47258983029/job 144793429834](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47258983029/job/144793429834) checkout `8ff6a212487ae0dce8aac3f36c6753d96bccdf59`, one CI-only workflow addition relative to production donor `ee9b3554ab51f30aaff11b2b0e79de9497249107`. Exact job source receipts: page coverage 42, distinct geometry 24, empty candidates 234, language regions 14, page OCR 32; complete extract suite 4501 and ingest 1592 PASS; overlapping suites not summed. Merge `e7a29ba628b591d518ba048cce2cbb9bb50ce7cb` includes the three OCR paths, not a new whole-platform verdict. Duplicate surplus geometry now blocks replacement independently of coverage. No claim that Ukrainian Ґ/ґ model quality is fixed.

**Current receiver and patch:** `e7a29ba628b591d518ba048cce2cbb9bb50ce7cb`, four independent commits beyond initial receiver 9cfc534, 23 beyond accepted d3acde0; full current exact-source run NOT_RUN. Add five already-present cross-module suites to each OS exactly once (portable utterance, ASR numeric boundaries, frozen exact-edition holdout, OCR coverage vs promotion, actual synthetic local TLS/TUF). The TLS test alone receives the existing explicit loopback allowance. Preserve all original workflow lines verbatim in order and all existing selectors; 235→240 Windows and 38→43 Linux strict suite selectors, plus two new admission cases in the already selected workflow test file. No production code, engine promotion, private assets, build or install. Static verification only at publication; new Python regression and exact source CI NOT_RUN.

### Поточна єдина матриця: 18 фінальних gate OPEN

База зрізу для всіх рядків — `e7a29ba628b591d518ba048cce2cbb9bb50ce7cb`. Докази source у таблиці фактично виконані на exact merged `d3acde01b91499e12bf56b1ded2cd6a56b9c4dc2` Windows unless separate exact evidence is specified. New base and future candidate do not inherit an acceptance verdict.

| № | Модуль / звичайний вхід | Критерій | Перевірений доказ | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений референс, один профіль і різні мови, стабільна ідентичність | OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | Точний текст, навігація, SAPI/Piper, вимова | Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS | OPEN — real native SAPI4/5, current TTS and hearing |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | Запис, DSP, мікшер, LUFS/true peak | Capture settlement 64, publication close 8 PASS | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | Локальна музика, MIDI/нейронні рушії, кеш | MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Локальний типізований план, згода, спільні production services | Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | ASR, таймкоди, WER/DER, мови та мовці | Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained; new numeric guard source pending | OPEN — noise/clean tradeoff, diarization/DER, supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | Відтворення, навігація кадрами, черга, конвертація | Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, терміни, оригінал, відновлення | Loopback 19, observer/schema 224, wire response 48 PASS | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані документи, OCR, точні джерела | Mixed corpus 1, TSV authority 13, gold metadata 37 PASS at merged d3acde0; separate #1845 exact OCR qualification: page coverage 42 PASS; native glyph FAIL persists | OPEN — verified glyph-capable model and large corpus |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | Ізоляція, дублікати, масштаб і відновлення | Retained assets 51, mixed corpus 1, gold metadata 37 PASS | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | Лексичний, семантичний, міжмовний пошук | Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS; frozen exact-edition holdout now selected, NOT_RUN | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Gold metadata 37, revision snapshot 6, Word transport 29 PASS | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, бюджет, без повторного списання | HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | Save All, crash/ENOSPC, restore, без replay | Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS on prior exact donor 02e48d8 | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, SBOM, права, update/rollback | Wheel license 507, update metadata 26, delivery admission 57 PASS; explicit TLS loopback regression selected, NOT_RUN | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 catalog identities, declaration separate from execution | Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

| Мовна можливість | Заявлена підтримка / declared | Фактичний bounded evidence |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu 18 source PASS; real NVDA NOT_RUN |
| TTS | Встановлений рушій і мовні ресурси | Exact #1821 actual public Piper route PASS, not acoustic acceptance |
| Клонування | Один дозволений профіль для доступних мов рушія | OmniVoice source contracts; prior GGUF/CPU inventory 646 declared IDs, not tested languages |
| Вимова | Engine/dictionary-specific | Normalization 228 and Piper stress 200 source PASS; listening NOT_RUN |
| OCR | Мови моделей OCR | Native exact installed Tesseract glyph FAIL, source text-authority PASS |
| ASR | Мови встановленої моделі | Historical actual public mixed split timing PASS; numeric guard source pending; quality not accepted |
| Переклад | Локальний рушій і доступна пара | Source loopback/observer PASS; linguistic quality remains OPEN |
| Пошук | Лексичний та локальний семантичний | Retrieval metrics 35 and model-free evaluation 31 PASS; synthetic exact-edition holdout selected, execution NOT_RUN; multilingual relevance OPEN |

Actual bounded integration routes on merged d3acde0: mixed document corpus 1, same-edition revision 6, gold metadata 37, real synthetic local HTTP + Flite/FFmpeg Studio 16, role render replay 2, ambiguous restore 4 PASS; not a single assembled native end-to-end session or human hearing verdict. Source command: python -B scripts/ci_check.py --jobs 2 <selected suites>; isolated TLS: python -B scripts/ci_check.py --allow-loopback tests/security/test_update_https.py. Final Windows/NVDA, rights, actual neural inference quality, signature and rollback stay OPEN. No final application build/install. Prior detailed entries are historical.


## 04.12.2026 — #1823 MERGED; актуальний зріз 18 вимог і реальні обмеження OCR

**DONE — source acceptance exact donor, not product release.** Donor `02e48d885b59b96d48d291bd67fc7678e03a6248`: independently parsed six push job logs; 305 strict receipts unique within jobs, all failed=skipped=pytest_exit=0. Separate PR-event run [47244170350](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244170350) actually ran both source jobs (not skipped): Windows 235/12336, Linux 38/1156, 0 FAIL/SKIP. Windows admission regression 4 PASS; Linux direct JUnit receipt gate 118 PASS includes that module, separately counted. No summing overlapping suites across jobs/OS.

| Exact push evidence | Strict suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244136410/job/144742767243) | 235 | 12336 | 0 | 0 |
| [Linux platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244136410/job/144742766597) | 38 | 1156 | 0 | 0 |
| [Windows recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244136566/job/144742766839) | 10 | 369 | 0 | 0 |
| [Linux recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244136566/job/144742767195) | 10 | 369 | 0 | 0 |
| [Windows import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244136507/job/144742766673) | 6 | 427 | 0 | 0 |
| [Linux import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47244136507/job/144742767039) | 6 | 427 | 0 | 0 |

**DONE — GitHub actually merged #1823** at `d3acde01b91499e12bf56b1ded2cd6a56b9c4dc2`. Receiver `a6f766dc2a00813f50e3e6bf9ba3a2f8cbc7dd1f`, common ancestor `33704bd6aa6913c41ca0d1536f3fb1a1b75ceccc`. Four complete, non-truncated recursive trees: ancestor 3614, receiver 3623, donor 3615, merged 3624 leaf records. 3601 unchanged, 17 receiver-only, six donor-only, zero divergent paths and zero unexpected merged mode/type/blob records. All 12 independent receiver commits retained. No canonical branch mutations. Exact merged runtime is distinct from tested donor; new exact source [run 47252261495](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47252261495) started on separate qualification ref at merged SHA; final outcome pending.

**Independent accepted-lane evidence, not transferred to merge SHA:** #1821 RES-06 exact donor `05824fafba008ef0097796b351f214f45b7a87cf`, [job 144741988752](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47243926820/job/144741988752), 833 PASS across eight strict suites, professional receipt module 68 PASS. Actual Piper two-line render, completed render reuse, actual Qwen direct review and actual direct Piper/verified replay all PASS. No human listening or professional clone quality claim. #1819 RES-08 exact donor `39bc9a6ea501ad18fb46f902e46e11ee19a4e8a7`, [run 47243529089](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47243529089), Linux 32 suites/1109 PASS, Windows 79/4540 PASS; actual Windows wx independent playback JSON 40 checks PASS, including five invalid positions retaining owned PCM and stopped Pause/Stop behavior, no physical audio or NVDA. Both PRs independently merged on receiver.

**DONE diagnostic execution / FAIL OCR quality, rows 10 and 18.** RES-10 [merged multilingual glyph evidence](../../scripts/qualification/res10/MULTILINGUAL_GLYPHS_20261204.md) identified missing Slovak letters and Ukrainian Ґ/ґ. Independent RES-15 Linux Tesseract 5.5.0 census: 161 installed traineddata files, 160 extracted LSTM alphabets, auxiliary osd has no extracted LSTM alphabet. None of the extracted NFC symbol sets contains Ґ/ґ, Ĺ/ĺ or Ŕ/ŕ; no standalone combining acute observed. Exact local ukr and slk SHA256 match RES-10. New synthetic native comparison, eight identical clean two-line fixtures (two fonts, positive and negative controls) × four configurations ukr, Cyrillic, ukr+Cyrillic, Cyrillic+ukr: 32 native calls exit=0, each config matched 0/24 expected Ґ/ґ, zero false target matches, CER 5.357%, all four negative controls exact. This does not establish a universal limitation of other upstream model releases; no automatic spelling repair or engine promotion. [Exact tested census script](res15-ocr-alphabet-20261204/census.py) and [exact tested probe](res15-ocr-alphabet-20261204/ghe_probe.py), Git blobs 566fc8afefec12fca4e00b7c131eddd672c83c2f and b1877bb874770429ac55babf60800600845206e0. Raw output SHA256 census 10147561cbe5d98163e1ad93d7f1cacd7f3a02f63e90d336fc932a05098a5204, probe dbf75e2758e71725768252888dc8c2553f9cf494b61ec8ae37d8b23fd03634a7; raw JSON delivered separately. Commands in that folder: python census.py; python ghe_probe.py. Windows, actual product OCR integration and human acceptance remain NOT_RUN here.

### Актуальний зріз: усі 18 фінальних gate OPEN

База цього зрізу для кожного рядка — `d3acde01b91499e12bf56b1ded2cd6a56b9c4dc2`. Source evidence у таблиці — виконані strict receipts donor `02e48d885b59b96d48d291bd67fc7678e03a6248` Windows, якщо окремо не вказана інша ревізія. Не переносити verdict на інтегрований SHA до його власного приймання.

| № | Модуль / звичайний вхід | Критерій | Перевірений доказ | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений референс, один профіль і різні мови, стабільна ідентичність | OmniVoice admission 31, language evidence 33, KX47 OmniVoice 37 PASS | OPEN — current real authorized multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | Точний текст, навігація, SAPI/Piper, вимова | Normalization 228, Piper reader 33/stress 200, SAPI admission 21 PASS | OPEN — real native SAPI4/5, current TTS and hearing |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Production 32, chapter metadata 556, real synthetic Flite/FFmpeg Studio 16 PASS | OPEN — long material, real authorized voices and listening |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | Запис, DSP, мікшер, LUFS/true peak | Capture settlement 64, publication close 8 PASS | OPEN — current native Studio, hardware recording and listening |
| 5 | audio/music.py; ui/audio_generation.py | Локальна музика, MIDI/нейронні рушії, кеш | MusicGen context 99, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Локальний типізований план, згода, спільні production services | Local step schema 22, review 7, real synthetic Studio 16; separate exact #1821 Qwen/Piper actual route PASS | OPEN — professional real voice/manual route and independent hearing |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | ASR, таймкоди, WER/DER, мови та мовці | Bridge 29, finalization 21, session guard 18 PASS; historical real ASR evidence retained | OPEN — noise/clean tradeoff, diarization/DER, supplied worker |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | Відтворення, навігація кадрами, черга, конвертація | Master playback preflight 742, cancel boundaries 193 PASS; separate #1819 native 40 PASS | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, терміни, оригінал, відновлення | Loopback 19, observer/schema 224, wire response 48 PASS | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані документи, OCR, точні джерела | Mixed corpus 1, TSV authority 13, gold metadata 37 PASS; exact local native glyph FAIL above | OPEN — verified glyph-capable model and large corpus |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | Ізоляція, дублікати, масштаб і відновлення | Retained assets 51, mixed corpus 1, gold metadata 37 PASS | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | Лексичний, семантичний, міжмовний пошук | Retrieval metrics 35, model-free evaluation 31, gold metadata 37 PASS | OPEN — held-out multilingual relevance and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Gold metadata 37, revision snapshot 6, Word transport 29 PASS | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, бюджет, без повторного списання | HTTP framing 119, gateway loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | Save All, crash/ENOSPC, restore, без replay | Project backup 34, publication close 8, ambiguous restore 4; 369 route PASS per OS | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Main menu 18, publication 35, Braille ABI 31 PASS; historical #1825 signed-driver failure | OPEN — actual NVDA speech, full menus, physical Braille/device |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, SBOM, права, update/rollback | Wheel license 507, update metadata 26, delivery admission 57 PASS | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 catalog identities, declaration separate from execution | Catalog 32, UI 14, language boundary 8 PASS; independent local glyph inventory above | OPEN — actual per-engine/per-feature language qualification |

| Мовна можливість | Заявлена підтримка / declared | Фактичний bounded evidence |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu 18 source PASS; real NVDA NOT_RUN |
| TTS | Встановлений рушій і мовні ресурси | Exact #1821 actual public Piper route PASS, not acoustic acceptance |
| Клонування | Один дозволений профіль для доступних мов рушія | OmniVoice source contracts; prior GGUF/CPU inventory 646 declared IDs, not tested languages |
| Вимова | Engine/dictionary-specific | Normalization 228 and Piper stress 200 source PASS; listening NOT_RUN |
| OCR | Мови моделей OCR | Native exact installed Tesseract glyph FAIL, source text-authority PASS |
| ASR | Мови встановленої моделі | Historical actual public mixed split timing PASS; quality not accepted |
| Переклад | Локальний рушій і доступна пара | Source loopback/observer PASS; linguistic quality remains OPEN |
| Пошук | Лексичний та локальний семантичний | Retrieval metrics 35 and model-free evaluation 31 PASS; held-out multilingual relevance OPEN |

Команда source acceptance: python -B scripts/ci_check.py --jobs 2 <selected suites>; Linux direct receipt gate additionally scripts/res15_check_junit.py --pytest --noconftest. Exact selectors, commands and direct receipts in primary logs. Both requested synthetic routes (document→library→search→citation and script→voices/takes→scene→export/recovery) passed in the bounded donor scope; actual authorized neural voice, long real material, hearing and actual NVDA not implied. #1825 diagnostic confirmed driver trust failure; do not weaken signatures. No final application build/install. All 18 product gates remain OPEN. Next: exact merged runtime qualification; model/native quality; final Windows/NVDA/signing/rollback.


## 04.12.2026 — #1804: exact source PASS; PR-event admission regression

**DONE — independently audited six actual push jobs on `afed98d3082c7f331b7c6bc279c1065b3bfc2451`.** 304 unique-in-job strict receipts; each pytest_exit=0, failed=0, skipped=0. Verified checkout identity in each log. Do not sum repeated suites across OS or jobs.

| Exact push job | Suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236421090/job/144716651134) | 234 | 12331 | 0 | 0 |
| [Linux platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236421090/job/144716650695) | 38 | 1156 | 0 | 0 |
| [Windows recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236421028/job/144716650184) | 10 | 369 | 0 | 0 |
| [Linux recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236421028/job/144716649720) | 10 | 369 | 0 | 0 |
| [Windows import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236420987/job/144716650196) | 6 | 427 | 0 | 0 |
| [Linux import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236420987/job/144716650355) | 6 | 427 | 0 | 0 |

**DONE — repaired retrieval contract:** 31 PASS including wrong-edition negative case, prior 7 local-review and 35 publication cases also PASS on exact donor. Mixed document corpus 1 per OS in route jobs; real local synthetic HTTP + Flite/FFmpeg Studio 16 PASS in Windows platform job. This is bounded source acceptance, not independent human quality or final installed product.

**FAIL — PR event did not execute either source job:** [47236430410](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47236430410) returned both jobs skipped. The workflow push selector admits `resonance/res15-qualification-*`, but both job-level PR conditions admit only `resonance/res15-pr-` or the explicit RES-03 prefix. The PR event is NOT_RUN, despite the separate successful push evidence. Fix both job predicates to admit the same-repository qualification prefix; retain same-repository constraint, all previous prefixes, exact head checkout, permissions and all strict selectors. Add four source contract cases in `tests/packaging/test_res15_workflow_admission.py` selected on Windows and Linux. The static workflow contract does not replace actual GitHub event execution; both new receipts remain NOT_RUN at publication.

**Receiver:** `33704bd6aa6913c41ca0d1536f3fb1a1b75ceccc`, donor common ancestor `abf6c51ae48769343854f1a646aec28cb74d9310`, 21 parallel receiver commits preserved. All five donor preimage blob identities equal the receiver's. Copy the three qualified test blobs byte-for-byte, extend the donor workflow narrowly, prepend this entry to the donor matrix without discarding history. RES-10 #1818 independently addresses its batch-state fixture and is not included. #99 merged; #152/#173/#199–202 open against canonical carr-library, not merged here. #1804 is no longer directly mergeable; keep it open until exact new receiver acceptance. New candidate source and PR-event execution NOT_RUN; physical playback, real NVDA, independent neural voice listening, actual multilingual qualification, final signing, installation and rollback not accepted. All 18 final product gates stay OPEN.

## 04.12.2026 — #1792: два виправлені модулі; новий дефект контракту RES-11

База нового receiver `abf6c51ae48769343854f1a646aec28cb74d9310`, донор `6c15ab44bdc11e0089d999f151adba5a9c049965`, спільна база `87c73fe5282441550dbf905f3c3426985dba15dd`. Receiver має 25 паралельних комітів / 21 змінений шлях, donor 4 змінені шляхи. Збіг preimage blob усіх чотирьох донорських шляхів перевірено через GitHub; переносимо лише їх та вузький тестовий патч RES-11. #1800 змінює інші два файли. #99 MERGED; #152/#173/#199–202 OPEN. Canonical branches unchanged.

**FAIL — exact #1792 integrated source gate**, не реліз. Прочитано шість первинних job logs, 300 квитанцій; усі унікальні в межах job. Повторювані сценарії між jobs не підсумовувати.

| Exact job | Strict suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47228819577/job/144690133082) | 230 | 11664 | 10 | 0 |
| [Linux platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47228819577/job/144690133712) | 38 | 1156 | 0 | 0 |
| [Windows recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47228819753/job/144690133293) | 10 | 369 | 0 | 0 |
| [Linux recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47228819753/job/144690132932) | 10 | 369 | 0 | 0 |
| [Windows import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47228819756/job/144690132948) | 6 | 427 | 0 | 0 |
| [Linux import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47228819756/job/144690133480) | 6 | 427 | 0 | 0 |

**DONE — попередні два вузькі виправлення #1792 на exact donor:** final review admission 7 PASS; marker/publication 35 PASS (усі сценарії модуля), 0 FAIL/SKIP. Не переносити verdict на новий receiver автоматично.

**FAIL — 10 з 30 випадків `tests/search/test_res11_model_free_evaluation.py`:** controlled `LibraryApp.add_text(self, workspace, title, text)` rejects `work_id` and `edition_id`. Exact current `scripts/evaluate_retrieval.py` explicitly derives both via domain-separated SHA256, requires returned edition identity and sealed source revision, and verifies citation metadata title independently. Production `application.py` accepts **metadata. Repair the fixture, not the guard: explicit keyword arguments, domain checks, edition-keyed documents and separate original title, initialize two-mode adapter via super, add wrong-edition negative case. All original cases retained, expected 31 cases. Static inspection only; new test execution NOT_RUN until CI. No production ranking change, no skip, no weakening of citation verification.

Bounded route receipts (Windows exact donor): mixed document corpus 1, same-edition revision 6, gold metadata 37 PASS; real local synthetic HTTP + Flite/FFmpeg studio 16 and role replay 2 PASS. Recovery/import jobs both OS above; authorized neural clone, long real material, independent human quality and actual NVDA speech remain NOT_RUN. All 18 final product gates OPEN. Existing detailed 18-row matrix and eight separate language categories retained below. No final app build/install. New exact receiver acceptance and all model/native/rights gates remain outstanding.



## 04.12.2026 — #1772 FAIL, виправлення двох застарілих test fixtures

**DONE — isolated executable confirmation, not full source/Windows CI.** The exact original assistant test blob `4a1f522cc9912c08ef5701a9c88d1454ddcf81b1` and corrected blob `4d338c4f01c67d4cca465669157622218404cd47` were copied and checked by Git blob SHA; actual preview closure was isolated from the unchanged product file (7238 characters, FNV-1a32 d7265542), real translator and review helper matched Git blob SHAs. Original: 7 FAIL; fixed: 7 PASS. Actual publication dialog file matched Git blob `9b39c50978409b493b9bb634cc7ce122d5b9f845`; selected fixture/test and validator excerpts checked by length and FNV-1a32. Original: 14 FAIL. First modal-fixture correction: 17 PASS / 1 FAIL (hidden stale empty-publisher assertion). Match the existing localized missing-publisher prompt, add explicit whitespace and invalid XML publisher cases; final: 20 PASS. Four irrelevant clip/marker cases were deliberately not selected in this isolated publication-only reproduction, not waived in full CI. Commands: `PYTHONPATH=src python -m pytest -q -p no:cacheprovider tests/assistant/test_res06_final_review_admission.py` and `PYTHONPATH=src python -m pytest -q -p no:cacheprovider tests/ui/test_publication_isolated.py -k 'not clip and not marker'` (isolated source excerpts, no native wx or app build). Total 21 reproduced old failures → 27 passing relevant cases, including six newly added cases. No production source changed by this patch. Receiver moved while preparing a refresh; retain the dedicated candidate branch and require comparison/requalification before merging. Full integrated exact-head CI remains NOT_RUN at this record; do not mark final gates closed.

**DONE — independent exact source log audit** [run 47217260483](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47217260483), tested SHA `10cac1c9dc9626d474e8874d3149761cf1f7cbc4`. Count below is restricted to unique `tests/...` strict JUnit receipts; script selectors and direct probes are not included.

| Job | Unique test-file receipts | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47217260483/job/144649933283) | 228 | 11477 | 21 | 0 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47217260483/job/144649932609) | 38 | 1104 | 0 | 0 |

**FAIL — RES-06 final review admission:** all seven tests in `tests/assistant/test_res06_final_review_admission.py` failed before meaningful review. Log explicitly records `name '_' is not defined`; current `show_assistant` defines the UI translator, but AST-extracted preview fixture omitted it. Bind the real existing translator for English; assert initial progress text, retain all six authority/fault cases and guided-command check.

**FAIL — RES-13 publication modal:** 14 failures, 15 passes in `tests/ui/test_res13_marker_publication.py`. Actual `audio_publication.py:90` requires `dialog.IsModal()` but fake Widget has no such method. Model modal lifecycle (enter, end, finally, destroy), retain all existing positive/negative validation checks, add four cases of duplicate confirm and deferred confirm after cancel across EPUB/DAISY. Do not remove production guards or skip tests.

Receiver `87c73fe5282441550dbf905f3c3426985dba15dd`: exact assistant/publication product and test preimages equal failed donor; previous workflow and matrix preimages equal #1772 original base. Receive #1772's additive workflow (all 584 earlier lines preserved in order) and historical matrix body without replacing independent product changes. Five further translation paths from newer receiver also preserved. Keep #1772 open until supersession is actually qualified. New source tests **NOT_RUN at publication**, no claim of release. The 18 requirement rows and eight language dimensions below remain open for final product acceptance; the two failing routes are explicitly not promoted. Actual model, listening, NVDA, install, signing and rollback not run in this audit.

## 03.12.2026 — #1754 source PASS; current receiver, OCR authority, isolated restore and accessibility

**DONE — independently read all six primary logs for #1754 exact donor `7c186241aa8da14fff91c84773ebe954c5714e68`.** Checkout identity confirmed in every job. Strict unique suite receipts, all pytest_exit=0, failed=0, skipped=0. No summing repeated scenarios across jobs or OS.

| Source gate | Windows suites / PASS | Linux suites / PASS |
|---|---:|---:|
| [Platform](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47206119654) | 230 / 12145 | 34 / 1035 |
| [Audio and recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47206119621) | 10 / 369 | 10 / 369 |
| [Document and citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47206119589) | 6 / 427 | 6 / 427 |

New inventory modules: 36 atomic registry, 23 voice inventory, 20 unavailable status on each OS, 21 SAPI worker admission on Windows only. Command `python -B scripts/ci_check.py --jobs 2 <selected suites>`. This is source evidence, not actual listening or NVDA. Source routes document→library→search→citation and script→audio/publication/recovery retain their prior scope; real neural voice quality is not inferred.

**DONE — receiver comparison:** base `619aaee3efb725fe7c54986119b3120bbe0008e4`, common ancestor `eeea27c994ba0702a0ce8156896a643d21a08bd4`. 51 receiver-side changed paths, both donor paths unchanged from ancestor on receiver; complete recursive receiver listing 3802 records (includes directories). Preserve all independent receiver paths. #1754 remains open/draft; GitHub reported not mergeable, so receive only its two changed files on a fresh branch without force or merging an untested composition.

**DONE — independent real ASR diagnostic review:** [primary job 144578293560](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47197144084/job/144578293560), exact source `a1dc557938f62f56fd106fd3e65673c7dcceb3ee`, checked against [retained summary](../acceptance/res07-vad-split-public-20261203/windows-summary.json). Seven controlled inputs, nine observations, 13 inference calls in split candidate. Ukrainian→English auto errors 17/31→1/31, English→Ukrainian 31/31→1/31; noisy Ukrainian 2/14→4/14, silence insertion 1→0. All file-level boundaries PASS, but four chunk-level boundary FAIL. Aggregate 100→54 absolute errors across diagnostic rows (not a general WER). Quality and timing NOT_ACCEPTED; no production promotion. New RES-07 work remains independent (#1771); no duplicate ASR change.

**Current CI patch:** add four already present portable synthetic regression files to both OS exactly once: `tests/extract/test_res10_tsv_text_authority.py`, `tests/storage/test_res12_ambiguous_runtime_restore.py`, `tests/assistant/test_res13_schedule_review.py`, `tests/reader/test_res13_braille_abi.py`. Retain all 264 prior strict selections; 234 Windows / 38 Linux = 272 requested. OCR text authority is not EasyOCR glyph qualification; isolated restore must retain old ambiguous ownership, schedule review uses deterministic control events rather than physical keyboard, Braille ABI uses synthetic ctypes rather than installed Liblouis. New exact execution NOT_RUN at publication. No production algorithms altered; full product, real NVDA, physical recording/playback, neural voice and language quality, signing and rollback remain OPEN. No final build/install.


## 03.12.2026 — #1751 MERGED; точні голосові/DAISY регресії, реальний SAPI5 та OCR FAIL

**DONE — source acceptance exact donor #1751** `332ad49ff1c764565276cc624f083eea8551fa25`, [run 47197376036](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47197376036). Незалежно прочитані два первинні журнали; checkout SHA підтверджено двічі в кожному. Усі 257 унікальних у межах job strict receipts (включно з двома scripts/qualification selectors), exit=0, failed=0, skipped=0. Не додавати повторювані сценарії між ОС.

| Exact job | Strict suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47197376036/job/144579145935) | 226 | 12045 | 0 | 0 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47197376036/job/144579143644) | 31 | 956 | 0 | 0 |

Чотири нові Windows модулі: OmniVoice final admission 31, preflight language evidence 18, KX47 OmniVoice 37, DAISY chapter metadata 508 PASS. Це source evidence, не реальна якість нейронного голосу. Mixed corpus 1 і local synthetic HTTP + real Flite/FFmpeg Studio 16 PASS. Команда `python -B scripts/ci_check.py --jobs 2 <selected suites>`; точні параметри в журналах.

**DONE — #1751 MERGED** GitHub підтвердив `8c878ca130be71d056d85f5e889864573ff071c1`; compare exact donor → merge: ahead=1, behind=0, 0 changed files. База до merge `a4d38fef88a96c044e70220e6803fd7628a5c714`. Не переносити verdict на наступний SHA. #99 merged to canonical, #152/#173/#199–202 open; не змінено канонічні гілки.

**DONE — незалежний перегляд реального SAPI5 та native Reader (окремий кандидат RES-02 #1748, не merged).** [Windows job 144575448132](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47196353237/job/144575448132) на `001a427184c92e927903846b97709294111a5173`: 59 distinct strict suites, 2431 PASS, 0 FAIL/SKIP, усі exit=0; окремо registry atomic 36 PASS (не додавати повторно). Реальний Microsoft David Desktop en-US SAPI5: 59988 frames / 24000 Hz, PCM SHA256 `2666d162e40bad74034e0ac209579bfe1866a2095e4ea3e11276502776421f52`; незалежний FFmpeg контроль 39992 frames. Native Reader 32 checks (перелік у JSON), exact source cursor, native focus, stop/release, immutable source; Ukrainian preparation 48 checks, preview/apply/Undo and original bytes. Physical playback/keyboard, NVDA, SAPI4, language quality NOT_RUN/NOT_CLAIMED. Артефакт 15771290204 не завантажувався повторно. Власник RES-02 продовжує інтеграцію #1748, не дублювати patch.

**FAIL — реальний EasyOCR glyph gate.** [Job 144573688913](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47195873762/job/144573688913), #1747, `61f22904ea75084540bc2ab8190d53fb080fb72c`: 480 CPU cropped-line executions (160 identical inputs x 3 settings), same model/runtime and input hashes confirmed by comparison, execution PASS, quality gate FAIL for all three; process exit=1 on assertion "No decoder passes the glyph gate." CER (%) from primary comparison:

| Corpus | greedy | beam 5 | beam 15 |
|---|---:|---:|---:|
| Positive glyph | 6.78 | 9.53 | 9.53 |
| Negative control | 6.47 | 10.31 | 10.31 |
| Ukrainian | 10.20 | 11.35 | 11.28 |
| Mixed | 11.85 | 20.06 | 20.06 |

All three settings miss 6/96 lowercase ґ and add 6 false uppercase Ґ in positive subset; mixed misses 3/32 lowercase and adds 3 false uppercase. No promotion or automatic correction; full page OCR, held-out accuracy and rights remain OPEN. #1742 large publication qualification still in progress (run 47195271079), not PASS. RES-10 owns OCR and scale fixes.

**Receiver refresh after publication.** Working HEAD advanced seven commits to `eeea27c994ba0702a0ce8156896a643d21a08bd4` (8 changed files); neither RES-15 target file changed. RES-02 #1748 voice registry and its new test cases are now in the shared receiver; also RES-06 handoff and RES-14 PDFium receipt changes. Compose on this exact tree without dropping any independent paths. The original qualification on `3f98ab9` cannot qualify these new changes; new exact CI required. Source gate adds tests already present; no competing product changes.

**Патч integrated CI:** missing existing registry atomic admission, voice inventory and unavailable-engine suites; add all three once on both OS; Windows also add SAPI isolated worker admission (native COM test double; filesystem fixture may skip on unsupported OS, therefore not added to Linux strict gate). All previous 257 selectors preserved; 230 Windows / 34 Linux = 264. #1748 updates the first module in its own separate candidate; here only current source selectors and matrix changed, not its production patch. New exact CI NOT_RUN at publication.

Актуальні дельти до canonical 18-row matrix below, base receiver `8c878ca130be71d056d85f5e889864573ff071c1`:
- 1/18: 86 new voice admission/preflight/KX47 cases on donor; not actual neural inference, timbre, or per-language qualification.
- 2/16: historical actual English SAPI5, native Reader and Ukrainian preparation evidence as above; no physical key/playback/NVDA claim.
- 3: 508 chapter metadata PASS on donor, not actual listening or DAISY native reader.
- 10/11/12/13/15: mixed corpus source route PASS; actual EasyOCR quality FAIL; full 5000-file publication pending.
- 4/5/6/7/8/9/14/17: no new product gate; retain existing independent evidence and known quality/security limitations.
- UI/TTS/clone/pronunciation/OCR/ASR/translation/search dimensions remain separate. Only historical English SAPI5 TTS execution and actual failed OCR diagnostic added here; no expansion of verified catalog coverage.

All 18 final product gates OPEN. No final application build/install. Next: exact composed source, qualified voice/translation/OCR/ASR routes, actual Windows/NVDA/listening/signing/rollback.



## 03.12.2026 — #1733 MERGED; актуальна матриця, голоси, DAISY та діагностика ASR

**DONE — source acceptance exact donor #1733, не реліз.** [Run 47185294840](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47185294840), exact SHA `f213b7e8315a1f5a39eeebc7ac5a6d3923753a98`. Незалежно прочитані два первинні журнали; 253 унікальні в межах кожного job strict receipts (включно з двома Windows scripts/qualification selectors), усі exit=0, failed=0, skipped=0. Direct native/pytest receipts не додавались до strict totals.

| Exact job | Strict suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47185294840/job/144535461642) | 222 | 11418 | 0 | 0 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47185294840/job/144535461315) | 31 | 956 | 0 | 0 |

П'ять нових модулів: publication flush/close 8 і gold citation metadata 37 PASS на кожній ОС; Linux legacy lease retirement 8, retained slots 8, per-lease race 4 PASS. Windows mixed corpus 1, real local synthetic HTTP + Flite/FFmpeg Studio 16, role render replay 2 PASS — не акустична кваліфікація.

**DONE — #1733 фактично MERGED**: `a4d38fef88a96c044e70220e6803fd7628a5c714`, receiver `c6d4e9f13f552ced2b71a9191829c91b73393ea2`, ancestor `424a45c362cdb65bda455d6377e4632c3962199e`. Four complete recursive leaf trees (3574 / 3577 / 3574 / 3577): 3547 unchanged, 28 receiver-only, 2 donor-only; 0 divergent paths and 0 unexpected merged leaf mode/type/SHA records. Prior #1721 closed as superseded, after verifying all 246 selectors and entire historical matrix body preserved. #99 merged to canonical, #152/#173/#199–202 open; canonical branches unchanged. Exact merged runtime is distinct from tested donor.

**DONE — independent ASR evidence review** [public Windows job 144535580601](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47185327442/job/144535580601), exact historical source `b2553a84574907417c673ad53eaf788dc89818bc`. Two matched nine-case comparisons, same PCM hashes and language selections, all duration boundary checks PASS. VAD reduced noisy UK errors 5→3 (35.71%→21.43%) and removed silence insertion 1→0, but introduced 1 error into previously exact clean UK (0→7.14%), left automatic bilingual 17/31 and reversed 18/31 unchanged, forced EN 30→29/31. Total absolute word errors across diagnostic rows 88→85, not a population WER and includes silence insertion. Per-window multilingual auto comparison (VAD off): 88→88, all nine deltas zero, silence still one inserted word. Do not promote either as overall quality fix; private supplied worker, native egress, diarization/DER, listening remain NOT_RUN here. Artifacts not downloaded again. RES-07 owns algorithm changes (#1745); RES-15 records evidence without duplicating implementation.

**Патч:** чотири поточні source test modules changed on merged receiver but absent from RES-15 strict gate; add Windows step for `tests/audio/test_kx47_omnivoice.py`, `tests/audio/test_res01_omnivoice_final_admission.py`, `tests/audio/test_res01_preflight_language_evidence.py`, `tests/audio/test_res03_chapter_metadata.py`. All 253 previous selections preserved, 257 total (226 Windows/31 Linux), each new selector exactly once; same strict exit/receipt contract, pinned runtime, no final build/install. DAISY requires local pinned FFmpeg/ffprobe; do not extend to minimal Linux job without its runtime. Actual new source gate NOT_RUN at publication; no transfer of donor verdict.

### Актуальний зріз 18 вимог

База цього зрізу для всіх рядків — інтегрований SHA `a4d38fef88a96c044e70220e6803fd7628a5c714`. Доказ у таблиці — лише exact donor `f213b7e8315a1f5a39eeebc7ac5a6d3923753a98` Windows strict receipts, якщо окремо не вказано іншу ОС/ревізію. Усі фінальні gate OPEN, критерії не послаблено.

| № | Модуль / звичайний вхід | Критерій | Перевірений доказ | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений референс, один профіль і різні мови, стабільна ідентичність | Runtime inventory 19, signal 89, named manifest 64 PASS; source contracts | OPEN — current real multilingual clone, timbre/listening, rights |
| 2 | reader/speech_normalization.py, reading_state.py; ui/reading_desk.py | Точний текст, навігація, SAPI/Piper, вимова | Normalization 228, Piper stress 200 PASS; historical Piper evidence below | OPEN — native SAPI4/5, current real TTS, stress/listening |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, окремі дублі, глави, WAV/MP3, повторний рендер | Production 32, real Studio 16, role replay 2 PASS | OPEN — long material and real voice end-to-end, DAISY current |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py | Запис, DSP, мікшер, LUFS/true peak | Capture settlement 64, publication close 8 PASS | OPEN — hardware recording and listening, native UI |
| 5 | audio/music.py; ui/audio_generation.py | Локальна музика, MIDI/нейронні рушії, кеш | MusicGen context 84, FluidSynth clock 183 PASS | OPEN — actual neural generation, rights, native playback |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Локальний типізований план, згода, спільні production services | Prompt Studio 222, local synthetic HTTP/Flite/FFmpeg 16 PASS | OPEN — real local LLM and full manual route |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | ASR, таймкоди, WER/DER, мови та мовці | Bridge 29, finalization 21 PASS; real matched ASR historical evidence above | OPEN — bilingual/noise/silence quality, supplied worker, diarization |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py | Відтворення, навігація кадрами, черга, конвертація | Master playback preflight 742 PASS | OPEN — actual device/keyboard and long conversion |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, терміни, оригінал, відновлення | Loopback 19 PASS; historical model quality not accepted | OPEN — actual translation quality, long jobs |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані документи, OCR, точні джерела | Mixed corpus 1, gold metadata 37 PASS | OPEN — real Ukrainian glyphs/OCR and large corpus |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py | Ізоляція, дублікати, масштаб і відновлення | Retained assets 51, mixed corpus 1, gold metadata 37 PASS | OPEN — 5000-file/large libraries, replay and restore |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py | Лексичний, семантичний, міжмовний пошук | Retrieval metrics 35, gold metadata 37 PASS | OPEN — held-out multilingual ranking and exact scale |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Цитата прив'язана до оригіналу/ревізії/сторінки; Word/Zotero | Gold metadata 37, revision snapshot 6, Word transport 29 PASS | OPEN — real Word/Zotero and independent citation checks |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, бюджет, без повторного списання | HTTP framing 119, loopback 19 PASS | OPEN — native vault, complete provider ledger |
| 15 | library_backup.py, pending_backup.py, audio/backup.py; ui/save_all.py | Save All, crash/ENOSPC, restore, без replay | Project backup 34, publication close 8, Linux lease 20 PASS | OPEN — complete native recovery graph and Windows lease equivalents |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UK/EN, усі меню, клавіатура, UIA/MSAA/NVDA, DAISY | Main menu 18, PDFium credits 11 PASS; not NVDA speech | OPEN — full menu/native keyboard/NVDA and DAISY |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, SBOM, права, update/rollback | Wheel license 507, update metadata 26 PASS | OPEN — actual signed release, distribution rights, rollback |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 catalog identities, declaration separate from execution | Catalog 32, UI 14, boundary 8 PASS | OPEN — per-engine/per-feature real language qualification |

| Мовна можливість | Заявлена підтримка | Фактичний bounded evidence |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu 18 source; current actual NVDA NOT_RUN |
| TTS | Встановлений рушій і мовні ресурси | Historical actual UK Piper reader 5 scenarios; current NOT_RUN |
| Клонування | Один дозволений профіль для доступних мов рушія | Source profile/PCM contracts; historical Vulkan evidence in KX47_OMNIVOICE_STUDIO_UK.md; no new listening/inference |
| Вимова | Engine/dictionary-specific | 228 normalization, 200 Piper stress contracts; listening NOT_RUN |
| OCR | Мови моделей OCR | Source mixed corpus and citation; actual Ukrainian glyph acceptance OPEN |
| ASR | Мови встановленої моделі | Actual historical public Small INT8, two matched comparisons; mixed/noise/silence quality OPEN |
| Переклад | Локальний рушій і доступна пара | Loopback 19 source; historical model quality not accepted |
| Пошук | Лексичний та локальний семантичний | Retrieval metrics 35, gold metadata 37, not held-out multilingual relevance |

Команда exact source evidence: `python -B scripts/ci_check.py --jobs 2 <selected suites>`, exact selectors and direct/natural runtime receipts in primary logs. Both source fixture routes confirmed at donor only. No final app build/install, no private artifacts transferred. Next gates: exact new integrated source; real authorized voice, ASR/OCR/music/translation and quality; actual full Windows/NVDA, signing and rollback.


## 03.12.2026 — прийнятий exact #1721, поточна композиція та межі ASR

**DONE — source acceptance exact donor #1721, не реліз.** Донор `70662a8b349f467b206b31fd14b048ca20fe3a49`, [run 47173274426](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47173274426). Незалежно прочитано два primary job logs; checkout збігається з донором. Кожен selector `python -B scripts/ci_check.py` має рівно одну strict receipt, усі failed/skipped/pytest_exit=0.

| Exact job | Strict suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47173274426/job/144492156883) | 220 | 11373 | 0 | 0 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47173274426/job/144492156441) | 26 | 891 | 0 | 0 |

246 receipts (включно з двома Windows scripts/qualification selectors: 85 і 33 PASS). Чотири нові модулі на кожній ОС: Piper reader 33, local step schema 22, autolink literals 34, batch result binding 9. 98 PASS на кожній ОС, не 196 унікальних тестів. Windows mixed corpus 1, real local synthetic HTTP + Flite/FFmpeg Studio 16, role render replay 2 PASS — source fixture routes, not final hearing or authorized neural clone. Direct pytest/native checks not added to strict total. 

Frozen receiver `424a45c362cdb65bda455d6377e4632c3962199e` advanced 29 commits from donor base 9a22ff7422692ff5ce27e0e9a721d0d67d2803a4. Both receiver paths (workflow and matrix) retain exact base blobs; no overlap on these two paths. #1721 remains open, not merged; this candidate receives both accepted donor files preserving all current receiver code, adds five existing regressions, and requires exact own CI. #99 merged to canonical, #152/#173/#199–202 open; do not transplant or alter canonical branches.

**DONE — independent real ASR evidence review**, separate exact historical product revisions and public Small INT8 runtime, not private supplied worker. [Stress job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47151549332/job/144414063712) source `36e10ba1abd0956e4e52139d6227d5fa8496d1df`: 7 distinct PCM inputs, 9 inferences, WER 0/14 clean and quiet UK, 5/14 noisy UK (35.71%), 0/17 clean EN, bilingual 17/31 auto and UK, 30/31 forced EN, reversed 18/31 auto. Silence: one inserted word with zero reference words, WER undefined, FAIL for zero hallucination. No boundary overruns, not timestamp accuracy. [Matched beam job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138164915/job/144365922075), source `bc5bbdb04d963b6ecdbacacfc37013dd42bad25b`: three natural Ukrainian records, 12 actual inferences, beam1 7/43 (16.28%) vs beam5 6/43 (13.95%) in each auto/UK mode. Recomputed ratios from primary logs; artifacts not re-downloaded. No population quality claim; no model promotion or default changes. Row 7 and language ASR: actual bounded public inference DONE, bilingual/noise/silence quality not accepted; supplied worker, native network isolation, diarization/DER, actual current inference and hearing remain NOT_RUN here.

**Патч integrated CI:** preserve every #1721 selector, strict receipt policy, pinned dependencies, exact checkout, trigger and runtime conditions. Add publication stage flush/close and exact gold citation metadata on both OS; add legacy lease retirement, late per-lease replacement and retained native slot lifecycle on Linux only (whole files contain POSIX-specific skips on Windows; strict gate rejects skips, so no weakening). Windows-specific acceptance of these lease cases remains separate, not implied by Linux. Source selector counts 220→222 Windows, 26→31 Linux. All five files exist in receiver; static selection uniqueness and retention PASS. New exact candidate CI NOT_RUN at publication. 
- 4/15: `tests/audio/test_res12_publication_flush_close.py`: preserves primary error and stage bytes during simultaneous flush/close failure; `tests/test_res12_legacy_lease_retirement.py`, `tests/test_res12_per_lease_release_race.py`, `tests/test_res12_retained_lease_slots.py`: no deletion of foreign objects, no ambiguous receipt replay, bounded native slots, actual subprocess crash.
- 10/11/12/13: `tests/search/test_res11_gold_metadata_binding.py`: exact original metadata authority, not merely internally consistent citation text; source-level regression, not full held-out multilingual relevance or native Word integration.
- 1/2/3/5/6/8/9/14/16/17/18: prior bounded evidence and unresolved gates unchanged; separate UI/TTS/clone/pronunciation/OCR/ASR/translation/search fields retained.

All 18 final product gates OPEN. No final application build/install. Next: own candidate exact-source CI and integration; actual supplied ASR and other model/material qualifications; Windows/NVDA, hearing, signing/rollback. Source contract tests do not establish acoustic/linguistic quality.


## 03.12.2026 — прийнято #1708, нові інтеграційні регресії і фактичний Piper

**DONE (тільки source acceptance #1708).** Exact donor `5a488248a7d35bcc418197c159b02a4899d27588`, [run 47162460962](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47162460962): незалежно прочитані два первинні журнали; checkout відповідає донору, кожен явний selector `python -B scripts/ci_check.py` має рівно одну strict receipt, усі failed/skipped/pytest_exit=0.

| Exact donor job | Unique strict suites | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47162460962/job/144453421144) | 216 | 11275 | 0 | 0 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47162460962/job/144453420669) | 22 | 793 | 0 | 0 |

У кожній ОС нові strict modules: measured mapping cancellation 8, PDFium SBOM identity 5, localized PDFium credits 11 PASS; це 24 випадки на ОС, не 48 унікальних тестів. #1708 фактично MERGED: `0d105b370f939bf5cd73565ce0b1413907e9cd03`. Workflow blob `116ce5f33c563dc1dc395b464b93b76f385ff08a` підтверджено у свіжому receiver `9a22ff7422692ff5ce27e0e9a721d0d67d2803a4`. Новий receiver має інші зміни RES-01/02/06/09/10, тому exact donor verdict не переноситься автоматично. #99 merged to canonical, #152/#173/#199–202 open; preserve independent candidates.

**DONE (незалежна звірка журналу реального Piper, окрема історична ревізія).** [RES-02 job 144366379833](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138288053/job/144366379833) підтверджує `c0cbf47d989ea06aa407d7a7f08f0c28d4a1ac30`, Piper 1.8.0, український manifest `7649059bc812d180ac4939673d21791b2b6a7cc34b75463f35cd33926a566f5b`, actual reader PASS cases=5, unittest 33+6+26, uploaded artifact [15745525866](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138288053/artifacts/15745525866). [RES-02 ledger](res02-piper-reader-20261203/README_UK.md) зберігає 9 WAV та їхні hashes, дві negative cases і три reader PCM cases. У цьому RES-15 прогоні перевірено первинний журнал, не повторно ZIP/WAV bytes. Модельна інференція та durable reader route — bounded historical evidence, не voice cloning, SAPI або слухове приймання. Фізичне відтворення, NVDA speech, acoustic stress review, distribution clearance NOT_RUN/not cleared.

**FAIL — мовна якість RES-09, не приховувати за зеленим runtime.** Незалежно прочитані три primary runtime logs: [HPLT 47125643603](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47125643603/job/144321151987), product `6bf52209ed942f98a3a2075b8ffe415fb5ae0d71`, source 30 PASS and SOURCE_RUNTIME_PATH_PASS; [Qwen 47093418814](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47093418814/job/144208000523), product `9a3829501a6dfa1d56daaabd8598fb49fe120f52`, 78 executed diagnostic rows, linguistic quality explicitly NOT_REVIEWED at execution; [MADLAD 47076692472](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47076692472/job/144149675580), `71fdb5850d7b041c8a747ba288dc4e1f6f7ef4ca`, successful diagnostic with retained artifact. Existing [cross-archive byte audit](res09-cross-archive-audit-20261203/README.md) records HPLT 80 pairs/18 export groups, Qwen 78 rows, persistent wrong word senses and name identity; [MADLAD beam review](res09-madlad-beam-20261203/README_UK.md) records 56 executed rows, two Russian-language outputs persistent at each beam. AI bilingual review, not professional human review or population accuracy. ZIPs were not independently downloaded a second time in RES-15. Current local model translation quality remains unaccepted; no silent automatic substitution, beam change or global fallback promotion.

**Патч source gate:** чотири вже інтегровані regression modules були відсутні в integrated gate. Додано кожний рівно один раз на Windows і Linux, не змінено старих selectors, dependencies, receipt policy, timeout, trigger scope чи runtime identity. Статичний contract: 216→220 Windows, 22→26 Linux, всі old selectors збережено, 4 new per OS. Фактичний CI нового SHA NOT_RUN at publication:
- `tests/reader/test_res02_piper_reader_probe.py`: PCM evidence, retained source/reader authority, watchdog.
- `tests/assistant/test_res06_local_step_schema.py`: explicit model tool arguments, no invented missing object.
- `tests/assistant/test_res09_autolink_literals.py`: exact Markdown URI literals, cancellation.
- `tests/e2e/test_res10_batch_result_binding.py`: completed import result identity, replay and source integrity.

Актуальні bounded зміни до 18 рядків (критерії та звичайні входи у canonical matrix нижче незмінні; base receiver `9a22ff7422692ff5ce27e0e9a721d0d67d2803a4`; жодна нова product gate не DONE):
- 2: actual Ukrainian Piper historical route above; remaining real SAPI4/5, full native reader/NVDA, hearing and pronunciation.
- 3/4/6/15: source donor measured mapping 8, local synthetic HTTP + real Flite/FFmpeg 16, role render replay 2; new model wire schema regression NOT_RUN. Complete authorized neural scenario→voices→takes→scene→export→restore remains OPEN.
- 9: URI literal regression NOT_RUN; multilingual semantic quality FAIL on historical model cases; human review and durable complete export on current product remain OPEN.
- 10/11/12/13/15: exact donor mixed corpus 1 Windows, archive directory import 1 per OS; new completed batch identity regression NOT_RUN. Full document→library→search→citation on current receiver, actual OCR and native Word/Zotero remain OPEN.
- 16/17: PDFium credits 11 and SBOM identity 5 per OS in donor, source-only. All actual menus, native navigation, NVDA speech, signing and rollback remain OPEN.
- 1/5/7/8/14/18: no new final acceptance; existing evidence remains exact-SHA bound. Language dimensions UI/TTS/clone/pronunciation/OCR/ASR/translation/search remain separate. Only Ukrainian Piper actual inference added as historical evidence; translation execution is not language qualification; do not promote other language capabilities or 135-catalog coverage.

No final application build/install. All 18 final product gates OPEN. Next: exact composed source qualification; current model and material routes (including OCR/ASR/clone and translation quality); actual Windows/NVDA, hearing, signing/rollback.

## 03.12.2026 — фактичне приймання інтегрованого f233e51

**DONE — source acceptance exact merged SHA**, не новий реліз. Прочитано два первинні журнали [run 47151111731](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47151111731), обидва SUCCESS; checkout і rev-parse підтвердили `f233e5107d1205534effe1d013cd5bfe91b17a0b`. В обох журналах незалежно перевірено кожну квитанцію `junit_passed, failed, skipped, pytest_exit`, унікальність шляхів і суми. Не переносити на новіший SHA.

| Exact merged source job | Unique strict suites | PASS | FAIL | SKIP | Subtests (separate) |
|---|---:|---:|---:|---:|---:|
| [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47151111731/job/144412519125) | 213 | 11251 | 0 | 0 | 27 |
| [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47151111731/job/144412518286) | 19 | 769 | 0 | 0 | 0 |

232 distinct-per-job strict receipts, all exit=0; pytest summaries independently agree with totals (213/19). Do not add overlapping Windows/Linux counts, or treat subtests as distinct cases. Windows count differs from donor (11190), actual merged result supersedes donor for this exact source. Commands: `python -B scripts/ci_check.py --jobs 2 <selected suites>`, exact selectors and runtime setup in linked logs. No new application build/install in this review.

Bounded exact merged evidence, updating the 18-row canonical matrix below without changing criteria:

- Rows 3/4/6/15: actual source production through local synthetic HTTP + real Flite/FFmpeg 16 PASS, role render replay 2, completion receipt 27. Scenario→voices→scene→export/reopen has fixture evidence; authorized neural clone, separate acoustic takes, complete crash/device recovery and listening NOT_RUN for this run.
- Rows 10/11/12/13/15: mixed corpus 1, same-edition revision citation 6, retained assets recovery 51 and archive streaming 352 PASS on Windows (archive and retained assets also Linux). Document→library→search→citation source route PASS; actual OCR accuracy, native Word/Zotero, large mixed real corpus NOT_RUN here.
- Rows 1/2/5/7/8/9/14/16/17/18: source regression scope only, no new independent model, hearing, physical keyboard/NVDA speech, signer or language-quality claim. Language dimensions remain separate and exact-engine bounded.
- Current receiver at audit `410919050c8b029c0e9d6f45940c34a89d527316` is ten commits ahead of tested f233e51; compare reports 12 changed paths (including native UI menu localization, PDFium credits/trust UI, associated packaging/UI tests, RES-10 process-death harness/workflow, documentation). New source/runtime acceptance remains separate; no carry-forward of the f233e51 verdict. #99 merged to canonical, #152/#173/#199–202 open; preserve independent candidates. #1673 and #1695 merged; historical RES-15 donors not to be reimplemented.
- Final product gates: all 18 OPEN. Exact current HEAD source acceptance, focused recovery/schema suites on the integrated revision, actual model quality and native/installed Windows signing/rollback remain separate. No final build/install by owner instruction.

## 03.12.2026 — #1673 прийнято і фактично інтегровано у cloud-handoff

**DONE (source/integration scope only).** [PR #1673](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1673) merged by GitHub at `f233e5107d1205534effe1d013cd5bfe91b17a0b`; receiver `e0da4d2d26d92a2c8b9c861e03fd24260f3ae587`, exact tested donor `ed6e7b50f81bb47b4b39d3daa9e23306c6daa305`, ancestor `555a5a7fbb7e449f1cb56745e6758da709a3cfe3`. All four recursive trees verified (3529 / 3536 / 3536 / 3543 non-tree entries, no truncation). 3490 unchanged, 29 receiver-only, 24 donor-only, zero divergent paths; **all 3543 merged leaf records exactly match the three-way expectation including mode/type/SHA**. No direct writes to main/canonical carr-library. #99 merged to canonical, #152/#173/#199–202 open at audit. Previous RES-15 receiver PR chain superseded for the integrated scope; no new production implementation.

Six primary logs independently read, exact checkout printed twice per job, 264 distinct-per-job strict receipts (not 264 unique files across jobs) all exit=0, failed=0, skipped=0. Direct executions and subtests separate; no cross-job aggregation:

| Job | Strict suites | Strict PASS | Additional direct PASS | Subtests (separate) |
|---|---:|---:|---:|---:|
| [Windows integrated](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138337569/job/144366561204) | 213 | 11190 | 51 | 35 |
| [Linux integrated](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138337569/job/144366560351) | 19 | 769 | 152 | 8 |
| [Windows recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138337696/job/144366559897) | 10 | 369 | 0 | 0 |
| [Linux recovery](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138337696/job/144366560439) | 10 | 369 | 0 | 0 |
| [Windows import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138337586/job/144366559715) | 6 | 427 | 0 | 0 |
| [Linux import/citation](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138337586/job/144366560720) | 6 | 427 | 0 | 0 |

Commands from exact CI under carr-library: `python -B scripts/ci_check.py --jobs 2 <selected suites>`, `python -X utf8 scripts/ci_check.py --jobs 2 <recovery or import suites>`, `python -B scripts/ci_check.py --allow-loopback tests/assistant/test_res06_real_studio_production.py`; exact selections, dependencies and raw receipts in linked logs/workflows. Mixed corpus source route document→library→search→citation PASS (1 per OS); local synthetic HTTP + real Flite/FFmpeg scenario→voices→scene→export/reopen PASS (16 Windows, role replay 2); no authorized neural clone or physical listening claim. New exact merged source check [47151111731](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47151111731) QUEUED at audit on branch resonance/res15-qualification-f233e51-merged-exact; separate recovery and schema workflows not yet confirmed on merged SHA. No transfer of donor verdicts to merged SHA.

### Актуальний зріз 18 вимог

Усі рядки: базовий integrated SHA `f233e5107d1205534effe1d013cd5bfe91b17a0b`; доказ нижче — **лише донор** `ed6e7b50f81bb47b4b39d3daa9e23306c6daa305` (Windows strict, unless explicitly per OS). Критерії/звичайні входи взяті з чинних канонічних рядків цієї самої матриці. Усі 18 фінальних gate OPEN, merged runtime NOT_RUN at audit; не підсумовувати overlapping counts.

| № | Модуль / звичайний вхід | Критерій | Перевірений доказ | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений WAV, один профіль, усі підтверджені рушієм доступні мови (мінімум дві у приймальному сценарії), редагована репліка, стійкість | OmniVoice runtime inventory 19, output signal 89, dordiai output identity 3, named manifest 64, dry stem 93 PASS; profile/PCM contracts, не acoustic inference. | OPEN — Actual two-language inference, allowed reference, listening, rights |
| 2 | reader/speech_normalization.py, reader/reading_state.py; ui/reading_desk.py, speech_preparation.py | Точний оригінал, вимова, SAPI/Piper, багатомовна навігація | Live Flite reader 2 PASS, speech normalization 228, Piper stress protocol 200 PASS; не SAPI 4/5 або повна вимова. | OPEN — SAPI 4/5, Piper, pronunciation, native reading and NVDA |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, дублі, глави, таймінг, WAV/MP3, вибірковий перерендер | Production 32, stem inventory 124, marker receipt 463, completion receipt 27, real Flite/FFmpeg Studio 16, role render replay 2 PASS; fixture scope. | OPEN — Script→voices→takes→scene→export→restore on multiple long materials |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py, recording_dialog.py | Фізичний запис, фейди/ефекти, кадри, LUFS/true peak, доріжки | Neutral timing 67, native positioned EOF 432, capture settlement 64, output inventory 51, effect placement 10 PASS; hardware capture/listening not established. | OPEN — Full scene DSP, effect undo, physical microphone and listening |
| 5 | audio/music.py; ui/audio_generation.py | Локальні процедурні, MIDI й нейронні маршрути, кеш, відновлення | MusicGen context 84, FluidSynth clock 183, generation intent 76 PASS; tests of contracts, не реальна генерація MusicGen/ACE-Step. | OPEN — Real Windows FluidSynth/SoundFont, ACE-Step, long neural generation and rights |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Типізований план, ручна згода, спільний сервіс і відновлення | Prompt Studio contract 222, real local synthetic HTTP + Flite/FFmpeg 16, local LLM wait 24 PASS; real LLM planning not established by this job. | OPEN — Complete production service→studio→manual approval and real local LLM |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | Наданий Whisper, таймкоди, TXT/SRT/VTT/JSON, WER, мови/мовці | Bridge integrity 29, terminal finalization 21, transcription service 51 і diagnostics 27 PASS (окремий recovery job); не WER/DER. | OPEN — Actual Whisper/diarization, mixed UA/EN, recovery and acoustic metrics |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py, media_conversion.py | Навігація точними кадрами, швидкість, закладки, відеопотік | Cancel boundaries 193, terminal commands 68, Windows payload authority 8, master playback preflight 742 PASS; фізичне відтворення не встановлено. | OPEN — Native player/device, speed/queue/bookmarks, Vorbis incompatible profiles and Windows encoder |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, оригінал, похідна, терміни, довга черга | Wire binding 48, observer schema 224, escaped shared index 52, local gateway loopback 19 PASS; не якість перекладу. | OPEN — Full export/store/recovery, actual UA↔EN local model and quality |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані PDF/OCR, формати, точність і незмінні оригінали | Mixed corpus 1, EPUB 13, archive stream 352, portability 54, OCR orientation contract 157 PASS; незалежна OCR-точність не встановлена. | OPEN — Mixed PDF/OCR, source layers and exact citations on assembled tree |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py, import_center.py | Ізольовані бібліотеки, дублікати, масштаб і відновлення | Mixed corpus 1, retained assets 51, registration 10, archive directory import 1 PASS; не повне масштабне приймання. | OPEN — Scale benchmark, isolation, import recovery and restoration |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py, advanced_search.py | Дослівний, логічний, тематичний, семантичний і міжмовний пошук | Model-free evaluation 30, retrieval metrics 35, federated search UI 198, semantic cache 22 PASS; не незалежна якість MiniLM. | OPEN — Held-out ranking, multilingual search and assembled library path |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Точне джерело/ревізія/сторінка, нотатки, Word/CSL/RIS/Zotero | Academic workflow 6 + 4, research 5, revision snapshot 6, Word transport boundaries 29, Word UI 40 PASS; не native Word/Zotero. | OPEN — Document→library→search→citation→Word/Zotero, independent exact offsets |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, еgress, бюджет і без подвійних витрат | Vault 32 direct checks, HTTP framing 119, delivery admission 57 PASS; loopback/credential scope, не платні провайдери. | OPEN — Exact integrated provider ledger, consent, vault, no duplicate charge |
| 15 | library_backup.py, pending_backup.py, audio/backup.py, operations/; ui/save_all.py | Ctrl+S/Save All, збої, черги, відновлення без replay | Project backup 34, audio backup 2, resource stage ownership 10, pending cancel admission 104, recovery 369 PASS per OS (overlap). | OPEN — Save All, crash/ENOSPC, complete job graph and verified restore |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UA/EN, усі меню, Alt, фокус, UIA/MSAA/NVDA, DAISY/EPUB/BRF | Main menu language 18, Studio output locale 30, search action locale 18, NVDA console 10 per OS PASS; не фактичне озвучення NVDA. | OPEN — All menus, physical Alt/focus, UIA/MSAA, NVDA, DAISY/EPUB/Braille |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, метадані, ключі, оновлення/відкат, SBOM і права | Wheel license evidence 507, update metadata 26, update path identity 55, installer bytecode fixture 13 PASS; не підписаний інсталятор. | OPEN — Exact rights/SBOM, signatures, update, native rollback and recoverability |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 ідентичностей; окремі декларації/виконання для кожної можливості | Catalog 32, UI 14, language boundary 8 PASS; не 135 кваліфікованих мов. | OPEN — 135 canonical identities, separate per-feature/per-engine execution, no invented languages |

| Мовна можливість | Заявлена підтримка | Фактичний bounded evidence (exact donor) |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | Main menu language 18, locale source tests; current actual NVDA NOT_RUN |
| TTS | Встановлений рушій і мовні ресурси | Flite 2 live + production 16 (not language catalog) |
| Клонування | Один дозволений профіль для доступних цільових мов рушія | Profile, signal and manifest source checks; real multilingual clone NOT_RUN |
| Вимова | Engine/dictionary-specific | 228 normalization, 200 Piper stress contracts; listening NOT_RUN |
| OCR | Моделі/мови встановленого OCR | Orientation/staging source checks; actual language accuracy NOT_RUN |
| ASR | Моделі/мови встановленого ASR | Service/terminal source checks; WER/DER on donor NOT_RUN |
| Переклад | Локальна модель і доступна пара | Local loopback 19 PASS, wire/observer contracts; quality NOT_RUN |
| Пошук | Лексичний та локальний семантичний | Mixed corpus and model-free checks; held-out multilingual relevance not accepted |

Next independent gates: exact post-merge source result; actual authorized voice/ASR/OCR/music/translation qualifications and hearing; complete Windows/NVDA/signing/rollback. Final application build/install NOT_RUN by owner instruction.

## 03.12.2026 — прийнятий exact #1662, збереження новішого RES-10

Frozen receiver `555a5a7fbb7e449f1cb56745e6758da709a3cfe3`, donor #1662 `ccf29c9c4918b6fc9b99588fb5074068ccad2a1d`, ancestor `9cf10b2e68fbad0f4b62d29578b1cd3e90add984`. Повні recursive trees (3514/3529/3521 non-tree entries; truncated=false): 3484 однакових, 27 receiver-only, 24 donor-only, 1 divergent. Єдиний перетин — `tests/e2e/test_res10_archive_directory_import.py`: новий receiver і donor однаково використовують CURRENT_SCHEMA_VERSION, відрізняються тільки діагностичним print. Збережено receiver blob `a8cf3497882c0bcc49822116baf8dbc5e68434d0` без зміни будь-якого assertion. #99 merged; #152/#173/#199–202 open. Не повторювати реалізації #1657/#1662.

DONE — усі три source workflow реально виконалися на точному SHA #1662; незалежно прочитано шість первинних job logs, підтверджено checkout і distinct strict JUnit receipts, нуль failed/skipped/nonzero у всіх strict receipts:

| Job | Strict suites | PASS |
|---|---:|---:|
| [Integrated Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47127297972/job/144327128701) | 213 | 11190 |
| [Integrated Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47127297972/job/144327129172) | 19 | 769 |
| [Recovery Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47127299412/job/144327141307) | 10 | 369 |
| [Recovery Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47127299412/job/144327140603) | 10 | 369 |
| [Import Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47127297798/job/144327128946) | 6 | 427 |
| [Import Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47127297798/job/144327127916) | 6 | 427 |

Strict counts only; direct pytest invocations and subtests not added; repeated modules across jobs not summed. Historical #1637 failure retained. On exact #1662 Windows, output inventory 51 PASS (prior 9 fixture failures resolved), master playback preflight 742 PASS, actual role render replay 2 PASS, live Flite reader 2 PASS, mixed corpus 1 PASS, citation revision snapshot 6 PASS. NVDA console diagnostic regression 10 PASS per OS (not actual speech). Document→library→search→citation source route PASS; production/reopen/backup source route bounded by selected fixtures; real model/voice identity, hearing and physical devices not certified.

Критерії та 18 рядків модулів/точок входу нижче збережено. Мовні поля UI/TTS/clone/pronunciation/OCR/ASR/translation/search незалежні; source results not language-quality qualification. Exact new composition, real inference/listening, actual NVDA speech on this SHA, all menus, signing/rollback NOT_RUN. All 18 final product gates OPEN. No final build/install. New composition requires own source evidence before merge.

## 03.12.2026 — відновлення запуску трьох source-gates та прийнятий RES-08

- Frozen receiver `9cf10b2e68fbad0f4b62d29578b1cd3e90add984`; донор #1657 `8f7c4443f85273de446c15e97a6b4db7015abbd3`; предок `6401cdbf17fe4191809b3b2bcd0fddc64a8eba8e`. Повні recursive trees (3474/3514/3481, truncated=false): 84 receiver-only, 25 donor-only, один перетин. У `tests/audio/test_res03_completion_receipt.py` новий receiver вже містить точне LRA=0.0 виправлення донора та шість додаткових негативних випадків; збережено receiver blob c7f1da07299fb15f893407b61ce6f3d021bb4d7d. Перенесено лише донорські зміни і три workflow trigger edits. #99 merged; #152/#173/#199–202 open. #1657 не прийнятий: push runs 0; [PR integrated run 47115677604](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47115677604) обидва jobs SKIPPED. Старий branch не відповідає жодному з трьох push allowlists або integrated PR job predicate. Не вважати SKIPPED доказом PASS.
- DONE: три source workflow push filters доповнено вузьким namespace `resonance/res15-qualification-*`; legacy branch allowlists, paths, exact SHA checks, dependencies and test commands retained. Static branch contract: 18/18 assertions (old candidate missed, current and future qualification admitted, prior allowlist retained, unrelated and protected branches excluded), not actual Actions execution. New branch `resonance/res15-qualification-9cf10b2-trigger-repair`; full source CI NOT_RUN at publication. No final app build/install.
- DONE: незалежно прочитано два primary job logs [RES-08 run 47116270700](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47116270700), exact donor `28868ee9f8cac0eeb34677ce2ede093d36e7b558`: Windows 68 pytest summaries / 4121 PASS; Linux 27 summaries / 756 PASS; no failed/skipped in those summaries. Actual Windows native wx controls, focus and FFmpeg PCM: 27 checks, PASS; physical keyboard/playback and NVDA NOT_RUN. Linux isolated kernel ENOSPC 11 PASS; actual process crash recovery 20 PASS. Historical exact donor only; do not aggregate cross-OS or overlapping suites. No carry-forward to this candidate. Receiver contains RES-08 merge at 57396d2. Rows 8, 15, 16 updated by this bounded evidence, not final readiness.
- Existing canonical matrix below retains all 18 module/entrypoint/criteria rows and eight separate language dimensions. Both current exact-head end-to-end routes, real OCR/clone/ASR/translation quality, hearing, physical devices, current NVDA speech, signing and rollback NOT_RUN. 18 final product gates OPEN.

## 03.12.2026 — приймання #1637, виправлення 11 невдалих сценаріїв тестових fixture

Frozen receiver `6401cdbf17fe4191809b3b2bcd0fddc64a8eba8e`; donor #1637 `0cc5ef2095077fb7a6e19b7db1f3d7b5c7bda50a`. Receiver advanced 37 commits from 6b89e8e; comparison returned 27 changed paths, none overlap the 24 donor paths. #99 merged to canonical, #152/#173/#199–202 open; no broad transplantation. #1637 remains unmerged; its metadata reports mergeable=false. This candidate replaces its scope, not a second production implementation.

Exact donor source checkout independently verified in all six job logs. Strict JUnit receipt totals (per job; overlapping test modules across jobs must not be summed):

| Job | Distinct receipt lines | PASS | FAIL | SKIP |
|---|---:|---:|---:|---:|
| [Integrated Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47105978354/job/144251789734) | 19 | 769 | 0 | 0 |
| [Integrated Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47105978354/job/144251790235) | 213 | 11156 | 11 | 0 |
| [Recovery Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47105978358/job/144251789402) | 10 | 369 | 0 | 0 |
| [Recovery Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47105978358/job/144251789803) | 10 | 369 | 0 | 0 |
| [Import/citation Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47105978311/job/144251789173) | 6 | 427 | 0 | 0 |
| [Import/citation Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47105978311/job/144251789495) | 6 | 427 | 0 | 0 |

Windows failures: `test_res04_output_inventory.py` 42 PASS/9 FAIL: snapshot hook omitted required keyword-only cancelled argument; production catches TypeError, injection never ran. Fix forwards actual cancellation callback before creating unreceipted artifact. `test_res03_completion_receipt.py` 19 PASS/2 FAIL: synthetic MP3 measurement set LRA=None while production requires finite nonnegative LRA even with unknown peak/level; change only LRA to 0.0, leaving unknown status and peak intact. No production verifier weakened. Isolated local contract probe (copied measurement predicate, simulated callback, real temp files): 11 FAIL before, 11 PASS after; not full module execution. Commands: STAGE=before python -m pytest -q --tb=no -p no:cacheprovider test_contract_probe.py; STAGE=after python -m pytest -q -p no:cacheprovider test_contract_probe.py. Full checkout DNS unavailable. Candidate full tests NOT_RUN at publication; run python -m pytest -q tests/audio/test_res04_output_inventory.py tests/audio/test_res03_completion_receipt.py plus existing exact-source CI. Documents→library→search→citation source route PASS on donor; no new native/inference result. All 18 final product gates and independent language dimensions retain OPEN. No final compile/install or direct protected branch edits.


## 03.12.2026 — прийнятий exact #1627, композиція чотирьох кандидатів

- DONE: точний донор #1627 `1963776defd0d8d57efe917d91dfddc98f677d5b`, [run 47096565798](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47096565798). [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47096565798/job/144218998590) Python 3.11.9, [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47096565798/job/144218998971) Python 3.11.18, pytest 9.0.2: **427 PASS, 0 FAIL, 0 SKIP на кожній ОС**, 6 distinct strict receipts, all pytest exit 0. Archive directory import 1, EPUB 13, archive streaming 352, archive portability 54, same-edition revision citation 6, mixed corpus 1. Exact checkout independently confirmed in both original logs. This is source-level document → library → search → citation acceptance, not native OCR or release acceptance. Managed OCR fixture is received but real engine NOT_RUN.
- Frozen receiver `6b89e8e7f56ac138bb6e93b7f38a12cac71f3a3d`. Receiver deltas from donor bases #1582/#1602/#1627/#1610 checked; no overlapping paths in the compare results, including subsequent RES-01 and RES-11 merges. Receive 20 exact code/test blobs: #1582 receipt hardening (9), #1602 audio/ASR/recovery (7), #1627 schema fixtures (2), #1610 NVDA diagnostic (2). The overlapping OCR fixture comes only from #1627. Preserve current receiver runtime and search/voice changes outside those paths. Three source workflows retain existing checks and add this branch to push triggers; focused audio/recovery gate additionally requires NVDA diagnostic regression. No final build/install.
- Historical #1602 359 PASS per OS; historical #1582 10866 Windows PASS + 1 FAIL / 749 Linux PASS + 1 FAIL (stale schema fixture, not reclassified); historical #1610 local extracted 10 PASS; e2 actual NVDA 5 EN + 5 UK PASS. Each remains bound to its own SHA. Exact composed CI and audio scenario → voices → takes → scene → export → recovery, real OCR/ASR/music/clone inference, listening, physical devices, current installed NVDA, signing and rollback **NOT_RUN** at publication. All 18 final product gates OPEN. Existing detailed matrix and independent eight language capabilities below remain authoritative.

## 03.12.2026 — приймання #1340, актуальні role/translation/ASR/UI контракти

- DONE: точний донор #1340 `78aad4dccf242760283c9be4c1682404b40f88af`, [run 46984802129](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46984802129), загальний SUCCESS. [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46984802129/job/143835457995): 185 різних суворих файлів, 9532 PASS, 0 FAIL/SKIP, exit 0 кожного; 51 пряма перевірка, разом 9583 PASS, 35 окремих підтестів. [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46984802129/job/143835458416): 206 PASS, 8 окремих підтестів. Не переносити ці результати на новий SHA.
- DONE: чотири попередні MP3 FAIL тепер PASS на справжньому pinned FFmpeg 9.1; весь `tests/audio/test_res01_dry_stem.py` — 93 PASS. Ідентифікатори `test_actual_listening_copy[12000-0-None]`, `[12000--3-None]`, `[48023-0-None]`, `[48023--3-None]` присутні у Windows-журналі як PASSED. Виправлення fixture, не нова нейронна кваліфікація.
- DONE: змішаний корпус 1 PASS, Flite/FFmpeg production 16 PASS (синтетичний локальний HTTP provider), повторний рендеринг 2 PASS, читалка Flite 2 PASS на донорі. Справжні inference/слухова оцінка/NVDA не випливають із цих тестів.
- Frozen receiver `ab7562c8a655124ddbd9c8aaea753ac803bc02e9`, ancestor `da50068fbbff86d7f911232bb02f32bee3c319e2`. Recursive trees без truncation: 2992 ancestor, 2998 receiver, 2995 donor; 2958 однакових листків, 32 receiver-only, 11 donor-only, 0 конфліктів; очікувано 3001 листок. Усі нові receiver paths зберігаються; production не перезаписується донором. #1340 mergeable=false за метаданими на момент аудиту; композиція від поточного receiver уникає цього старого стану. #99 merged; #152/#173/#199–202 open.
- Додано до комплексного CI сім наявних receiver tests: `tests/assistant/test_res09_escaped_backticks.py`, `tests/assistant/test_res09_escaped_shared_index.py`, `tests/assistant/test_res12_translation_preflight.py`, `tests/audio/test_res03_role_effect_boundaries.py`, `tests/test_res07_runtime_finalization.py`, `tests/ui/test_res13_marker_publication.py`, `tests/ui/test_res13_studio_action_locale.py`. Перевірено 201 унікальних шляхів. Нове Windows/Linux приймання **NOT_RUN** на момент публікації; нуль нових runtime тверджень. Нативний ASR model inference, слухова якість, фізичні пристрої, actual NVDA, підпис і відкат залишаються NOT_RUN; усі 18 фінальних напрямів OPEN. Мовні поля UI/TTS/clone/pronunciation/OCR/ASR/translation/search незалежні; декларації не зараховувати як виконані тести. Main, canonical carr-library і cloud-handoff прямо не змінюються; final application build/install не виконується.


## 02.12.2026 — незалежний аудит #1323 і приймання gapless MP3 fixture

- Точний перевірений донор #1323: `10b7786fbaf66322d030d75eb3fdac1ab9996a15`, [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46974751402/job/143798973448), [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46974751402/job/143798973984). Windows **FAIL**: 185 суворих наборів (184 PASS, 1 FAIL), 9485 PASS + 51 пряма перевірка = 9536 PASS; 4 FAIL, 0 SKIP. Linux **206 PASS**, 8 підтестів. Не переносити PASS на іншу ревізію.
- Відтворені чотири відмови `test_actual_listening_copy` (12000/48023 frames × 0/-3 dB) на pinned FFmpeg 9.1: decoded geometry differs from PCM master. Інші 89 сценаріїв цього набору PASS. Native dry stems, metadata, marker receipts and exact positioned EOF do not certify actual OmniVoice model inference.
- Встановлена розбіжність fixture/production: `audio/ffmpeg.py::transcode` використовує `libmp3lame` і `correct_ffmpeg_mp3_delay`; тест раніше викликав FFmpeg без production gapless repair. У новому fixture явно вибрано encoder, 192k і чинний repair для приватного вихідного файлу. Очікувана геометрія repair походить від фактичного fixture, не від master: короткий, mono, rate та інші негативні випадки мають залишитися помилковими. `verify_listening_copy` і точна вимога frames не змінені. 15 обов'язкових випадків збережено. Новий pinned Windows результат **NOT_RUN** при підготовці.
- Receiver `da50068fbbff86d7f911232bb02f32bee3c319e2`; спільний предок `3cf38d7545acc6c3e6aac4c86aa75f720ba425ee`. Повні recursive trees (не truncated): 2975 ancestor, 2992 receiver, 2978 donor; 2946 unchanged, 39 receiver-only, 10 donor-only, 0 conflicts; очікувано 2995 leaves. Отримано попередні 10 donor files зі збереженням актуального production source і окремого fixture patch. 192 унікальних тестових шляхів workflow існують. Protected branches unchanged.
- Додаткові докази #1323: named voice authority 64 PASS; marker receipts 248 + integration 10 PASS; Unicode export 17 PASS; master playback preflight 658 PASS; positioned native EOF 432 PASS; search input identity 31 + 40 PASS; UK/EN UI output/preview 30 + 10 PASS. Mixed document corpus 1 PASS, native reader Flite 2 PASS, role render replay 2 PASS. Не зараховувати ці виконання вдруге до 9536.
- Фінальні 18 напрямів OPEN. Реальний нейронний інференс, слухова якість, фізичні пристрої, actual NVDA, підпис і відкат **NOT_RUN**. Збережені окремі мовні колонки. Без компіляції/інсталяції фінального продукту.


## Поточний цикл 02.12.2026 — приймання #1298 і receiver 3cf38d7

Frozen receiver `3cf38d7545acc6c3e6aac4c86aa75f720ba425ee`, донор #1298 `3a740a0f0a3af6b550301d371c585ae517838225`, спільний предок `2b80098c01bcfb1ed276404bf1fbf847d4e693ef`. Повні три recursive trees (без truncation): 2901 однаковий листок, 67 receiver-only, 10 donor-only, нуль divergent; 2978 листків у запланованому об'єднанні. Новіший код не замінено. Збережені зміни голосового профілю, production markers, player, Studio UI, MIDI, OCR, semantic identity, wxPython notices. #99 merged у carr-library; #152/#173/#199–202 відкриті; #251 відкритий, окремий кандидат, без масового перенесення.

DONE — незалежний аудит точного донорського [CI 46962488903](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46962488903). [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46962488903/job/143754127511): 174 суворі набори, 7749 PASS, zero failed/skipped/nonzero; 32 vault + 4 inventory + 3 suite admission + 12 actual export recovery = 51 direct PASS; **7800 test executions**, 35 subtests separately. [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46962488903/job/143754128447): 122 strict + 35 vault/inventory + 46 receipt + 3 admission = **206 PASS**, 8 subtests. No cross-OS summing; no carry-forward of PASS to new SHA.

On #1298: mixed document/library/search/citation 1 PASS (51.02s); Flite/FFmpeg plus synthetic loopback HTTP real studio 16 PASS (230.59s); real role edit/reopen 2 PASS (99.78s); live Flite reader 2 PASS (5.84s); stage ownership 18 PASS; actual Windows export recovery 12 PASS (two explicit selected functions, POSIX mutation cases not claimed). These are source tests, not final installed/NVDA or neural inference acceptance.

New exact-source workflow adds 11 test files across voice/stem, measured markers, master playback, Unicode output/native PCM, semantic identity and localized Studio. 194 distinct test file paths checked in planned tree. No permissive skips: named manifest needs pinned NumPy, native PCM/dry stem require verified FFmpeg. Timeline symlink and real OCR fixtures not added to strict Windows suite until platform dependencies are explicitly qualified. New composite runtime NOT_RUN at preparation. No final build/install. Prior full matrix retained below; current final 18/18 OPEN, original criteria/entrypoints remain authoritative.

| № | Стан доказів (точний #1298 або позначено NOT_RUN) | Незакрита дія |
|---|---|---|
|1|Контрактні voice PCM; new named/dry stem NOT_RUN|Дозволений профіль, real multilingual inference/listening|
|2|Flite live 2 PASS|SAPI/native reader, вимова, NVDA|
|3|Real studio 16 PASS; new markers NOT_RUN|Голоси, окремі дублі, точний chapter/master/export/restore|
|4|Replay 2 PASS; new positioned EOF NOT_RUN|Фізичні пристрої, DSP listening|
|5|Historical FluidSynth native, current source contracts|Real MusicGen/ACE-Step, слухова якість|
|6|Local synthetic HTTP + real audio|Real local LLM and approvals|
|7|Source integrity contracts|Real ASR, diarization/WER|
|8|Actual Windows export recovery 12 PASS; master preflight NOT_RUN|Gapless, physical playback, full format/device coverage|
|9|Wire/observer source contracts|Actual local translation quality|
|10|Mixed corpus 1 PASS; previous real OCR|Real new recovery OCR across materials|
|11|Mixed corpus 1 PASS|Full corpus and assembled app|
|12|Source search contracts; new identity tests NOT_RUN|Held-out relevance and source authority|
|13|Citation in mixed corpus; new Studio locale NOT_RUN|Native Word/Zotero, citation workflow|
|14|Vault 32 + inventory 4 PASS (Windows)|Complete permission/egress/ledger review|
|15|206 Linux total; 18 stage ownership and 12 export on Windows|Physical/power loss, complete restore graph|
|16|Prior native contracts; new locale NOT_RUN|All keyboard routes and actual NVDA speech|
|17|Update/identity source contracts|Signed release, rights, rollback|
|18|Separate language evidence below|Full engine-specific qualification|

| Мовна можливість | Заявлена підтримка | Виконаний доказ / межа |
|---|---|---|
|Інтерфейс|UK/EN release|Source UI contracts, new Studio locale NOT_RUN, actual NVDA NOT_RUN|
|TTS|By installed engine|Flite real source 2 + studio 16 (overlap); not every target language|
|Клонування|One authorized reference across supported engine targets|PCM/manifest contracts only; real inference NOT_RUN|
|Вимова|Engine/dictionary-specific|Prior source normalization and Piper contracts, real listening NOT_RUN|
|OCR|Installed model-specific|Mixed corpus source PASS; historical UK/EN Tesseract evidence not transferred|
|ASR|Installed model-specific|Source contracts; real multilingual WER/diarization NOT_RUN|
|Переклад|Installed local model/pair|Wire contracts, real quality NOT_RUN|
|Пошук|Lexical and local semantic|Mixed corpus source PASS, independent held-out evidence not transferred|

Next: exact composite CI; independent real model and language quality probes; physical Windows/NVDA and signing/rollback gates. Existing matrix history and detailed entrypoints follow.

## Історична матриця та критерії (не поточний SHA)

## Цикл 2026-12-02 — перевірений #1291 і відновлення на 2b80098

- База `2b80098c01bcfb1ed276404bf1fbf847d4e693ef`; донор `c4da89cb1d18669b08e4fc0bedfc6de50ff89f0d` (#1291), спільний предок `06a88e29f4fd0fd1ccec6558a09041f9cc20c5a5`. Три повні recursive trees (2949/2952/2952 leaf paths; truncated=false): 2934 незмінних, 11 receiver-only, 10 donor-only, 0 конфліктів. Збережено актуальне backup.py, operations/_state.py, conversion/office.py та їхні тести й PDFium provenance. #99 merged; #152/#173/#199–202 open; #251 та інші відкриті PR не вважаються автоматично включеними.
- DONE: [Windows #1291 exact source](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46953096816/job/143719670342), checkout `c4da89cb1d18669b08e4fc0bedfc6de50ff89f0d`: 172 strict receipt lines / 7731 PASS, zero failed/skipped/nonzero pytest exits; 39 additional direct tests = 7770 executions, 35 reported subtests separately. SUCCESS. [Linux exact #1291](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46953096816/job/143719669790): 188 PASS + 8 subtests. SUCCESS. Не переносити ці verdicts на receiver.
- DONE exact donor: mixed corpus 1 PASS (47.53 s), Flite reader 2 PASS, role render replay 2 PASS (98.53 s), production Flite/FFmpeg 16 PASS (254.69 s pytest; synthetic loopback HTTP). Eight new files: music clock/intent 490 PASS (87+144+183+76), translation wire/observer 272 (48+224), live reader/appearance 90 (19+71), total 852 already included in 7770. Не доказ neural quality, physical output, actual NVDA speech.
- New CI retains all donor tests, adds 2 required full stage-ownership suites both platforms and 2 explicit real FFmpeg export recovery function selectors on Windows, expected 8+10+12 cases. Three same-size mutation cases are POSIX-specific by design; exact receiver commit description cites donor 5cd45f2 run 46952365762 (36 Linux PASS, 33 Windows PASS and 3 platform skips), not independently accepted here. No skip policy weakened. Native Office tests are NOT_RUN in this composite workflow (separate real Office dependency). New CI results NOT_RUN at publication.
- 18 final product gates OPEN. Existing canonical module/entry/criteria rows and eight language fields below remain authoritative; attach this cycle evidence to exact donor SHA only. Interface UK/EN source/native control evidence is not NVDA speech; TTS Flite real, engine-specific; clone/pronunciation contract separate; OCR earlier real UK/EN Tesseract evidence separate; ASR and translation new contracts not real multilingual quality; search mixed E2E and retrieval checks, not answer-quality guarantee. Actual neural voice/music/ASR/translation, hearing, physical devices, all menu NVDA, signing and rollback NOT_RUN. Final app not built or installed.


## Цикл 2026-12-02 — приймання #1274 та receiver 06a88e2

- База `06a88e29f4fd0fd1ccec6558a09041f9cc20c5a5`, donor `3e13f18bdb41b3fc6270448f8f29a05b72308240` (#1274), merge base `af326223429349fb798a3f0e868849c189bf4427`. Повні recursive trees без truncation: 2944 / 2949 / 2947 leaf entries. 29 receiver-only changes, 10 donor-only, 0 divergent paths, no deletions. Збережено актуальні engines/music/Piper/live reading, generation intent, translation wire observer, archive evidence, wheel/SBOM inventory. Донорські зміни стосуються попередніх integration checks, матриці й workflow; не перезаписувати виробничі файли receiver. #99 merged; #152/#173/#199–202 open. #251 — окремий кандидат, не переносити його runtime PASS.
- DONE: [Windows exact #1274](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46940639316/job/143673925129), checkout `3e13f18bdb41b3fc6270448f8f29a05b72308240`: 164 distinct strict receipts / 6808 PASS, 0 FAIL, 0 SKIP, all pytest exit 0. Direct vault 32 + inventory 4 + suite admission 3 = 6847 test executions total; subtests separate. SUCCESS. [Linux exact #1274](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46940639316/job/143673924522) SUCCESS, previously verified 188 PASS + 8 subtests. No transfer to new SHA.
- DONE exact donor routes: mixed corpus 1 PASS (51.83s), real Flite/FFmpeg plus synthetic loopback HTTP 16 PASS (235.62s), role replay 2 PASS (93.52s), reader Flite 2 PASS. New planning/hybrid 7 files / 103 PASS (12+12+18+1+15+19+26). Speech normalization 213, Piper stress 115, main menu 18, Word citations 40, OSD 157 PASS, all included in 6808. Receipt gate 34+12 PASS. Actual neural voice clone, physical device, hearing and NVDA NOT_RUN.
- New CI explicit push allowlist entry, 8 additional exact receiver test files: 4 music clock/intent; 2 translation observer/schema; 2 reader appearance/live intent. Checked 180 unique selected Python paths exist. Conditional archive hardlink tests left to their independent qualification; no test removed. New integration source/runtime NOT_RUN at publication.
- 18 final product gates OPEN. Existing canonical module/entry/criteria matrix and all eight language capability dimensions below remain authoritative; current evidence attached only to precise SHA. UI UK/EN source checks; TTS engine-specific real Flite donor only; clone and pronunciation per engine, contract-only; OCR previous actual Tesseract UK/EN proof separate; ASR model-specific input contracts; translation observer not real quality; lexical/semantic search contracts and mixed route, held-out quality separate. No final app build/install, signing/rollback NOT_RUN.

## Цикл 2026-12-02 — відновлення маршруту CI та актуальна інтеграція

- База `af326223429349fb798a3f0e868849c189bf4427`; донор `eda4cd0e0c973be4195f16f6c28bca1752835756` (#1266); спільний предок `a9d31de2099af598a2a3ee19c5d0cc4da3b530aa`. Три повні recursive trees: 2940 / 2944 / 2943 листків. 15 змін лише актуальної гілки, 10 лише донора, 0 конфліктів. Збережено актуальне локальне JSON-планування, контроль terminal/cancel гібридного пошуку, перевірку source evidence, FluidSynth, PDFium notices. Не переносити PASS між SHA.
- #1266: exact-head API actions/runs і check-runs повернули 0; попередній branch не включений у push allowlist; PR уже diverged (16 behind, 1 ahead); причина відсутності PR-event не встановлена. На новій окремій гілці `resonance/res15-receiver-af32622-current-planning` явний push allowlist entry, наявний PR gate збережено. Це виправлення конфігурації, не доказ запуску. Поточний CI NOT_RUN до одержання журналів.
- Структурна перевірка: усі 172 унікальні шляхи Python-тестів, вибрані workflow, існують у складеному дереві. Додано 7 актуальних файлів JSON planning і hybrid search. Native FluidSynth opt-in Linux suite не додано до Windows (потребує RES05_NATIVE_FIXTURES=1 та ліцензійних fixture assets). Старі 6162 Windows / 176 Linux PASS належать лише #1227; 46 локальних receipt regression — #1266. Не зараховувати новому SHA.
- 18 вимог та окремі вісім мовних можливостей нижче збережено. Обидва маршрути exact-head NOT_RUN, actual neural inference, listening, NVDA speech, native devices, signing/rollback NOT_RUN. Не встановлювати і не збирати продукт.

## Поточний цикл — 02.12.2026: receiver a9d31de, контроль фактичного виконання

- Exact receiver `a9d31de2099af598a2a3ee19c5d0cc4da3b530aa`, tree `23e827e26c76022530efbfd570f79a45edad8c9c`; donor `b726ecb34d7e34e430e0b96fac4a72ad4e777737` (#1250), common ancestor `874b6538aef014f592975e36bdc0f27ff42f29ac`. Three complete recursive trees, 2935/2940/2937 leaf paths, no truncation. 14 receiver-only changes, 9 donor-only changes, zero divergent paths, no deletions. Preserve newer Piper, spelling, overlay, progress labels and RES-10 evidence. #99 merged; #152/#173/#199–202 open.
- #1250: API exact-head push runs empty; pull_request event [46926849553](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46926849553) is unrelated RES-05 and skipped. No RES-15 PASS for that SHA. Last confirmed comprehensive candidate remains #1227 (6162 Windows /176 Linux, 8 subtests separately). No assertion about why push trigger was absent.
- DONE: exact donor script blob d74982e20b46c54eb48030cc548d1a88e092f89f reproduced eight false-green direct pytest invocations (collect-only, setup-only, help, version, fixtures, fixtures-per-test, no-op/partial runtestloop). Synthetic 12 cases: baseline 8 FAIL/4 PASS, fixed 12 PASS/0 FAIL. Python pytest 9.0.2. Require selected and successful normal call-report node-ID Counters to agree; subtest reports do not inflate execution count. Preserve explicit selectors and existing XFAIL/XPASS/skip/deselection guards. Code blob 9fc0f9ce8625ea54849816e6e9dc602a612f1954; test blob 078aace42cb2f66dbaac90f5516d40986aba1a97. Local command PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q after/tests/packaging/test_res15_required_execution.py. Isolated test gate only, not product runtime.
- Add source-only pull_request route for same-repository resonance/res15-pr-* candidate heads targeting cloud-handoff when workflow changes; old push allowlist retained, new candidate does not match it. Compare checkout against event's exact head SHA on both OS, not synthetic merge SHA. Add required execution regression on both OS; Windows also selects current recorded overlay intent and bilingual spelling review. No source production replacement. New integrated execution NOT_RUN until CI evidence.
- All 18 final product gates OPEN. The eight language dimensions and full canonical module/entry/criteria matrix below retained. Actual neural model quality, listening, physical devices, NVDA speech, signing and rollback NOT_RUN. Historical OSD 23/24 exact orientation, 4 safe refusals including short/empty pages, not text recognition quality. No final app build/install.

## Поточний цикл — 02.12.2026: receiver 874b653, приймання #1227

- Exact receiver `874b6538aef014f592975e36bdc0f27ff42f29ac`, tree `f69ae377b7301dcc4616736a8e034403b259f72a`; donor `8eaba3f8b83e39a74619c084cef6cdf5ab537a46`; common ancestor `2265b951c4cb829f445ae18189086bb7ff4c996d`. Complete recursive inventories: 2924 / 2935 / 2926 leaves, no truncation. 34 receiver changes, nine disjoint donor changes, no deletion or divergent path. Preserve receiver production, including cache I/O, music ownership/version, Studio deferred playback, speech normalization, Word and language labels. New candidate source tests NOT_RUN at publication.
- DONE: [Windows exact #1227](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46914649928/job/143579166803) checkout 8eaba3f, 144 strict suite receipts / 6123 PASS, 0 FAIL, 0 SKIP, exit 0. Direct vault 32, inventory 4, suite admission 3 = 6162 PASS total, plus 8 subtests. SUCCESS. Mandatory OSD 157/157 PASS; closure of #1208 missing wrapper admission defect. Piper runtime 30, stem geometry 332, mixed corpus 1 (51.88s), real Flite/FFmpeg plus synthetic loopback HTTP 16 (257.20s), role replay 2 (94.05s) all PASS within strict total. [Linux exact #1227](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46914649928/job/143579167624): 104 strict + 35 vault/inventory + 34 receipt gate + 3 suite admission = 176 PASS plus 8 subtests, SUCCESS. Historical results cannot qualify the new receiver.
- Add eight previously unselected current test files in three strict Windows groups: cache I/O and owned stream, FluidSynth CLI version, Studio deferred resume, main menu language, speech normalization, diagnostic admission and Word callbacks. Existing updated language-matrix UI and ASR input-binding suites remain selected. Unclaimed music workspace suite has conditional hardlink/symlink/FFmpeg skips; do not silently admit them through strict CI. Native FluidSynth runtime, actual Word integration, acoustic evaluation and physical devices retain separate prerequisites.
- Language dimensions (declaration vs executed proof): UI UK/EN / existing source tests; TTS engine-specific / real Flite plus Piper identity 30; clone engine-specific authorized reference / source contracts only; pronunciation lexicon/engine / protocol only; OCR selected model / OSD contract 157, real OCR quality separate; ASR model-specific / input identity only; translation selected local model / source UI and separate historical qualification; search lexical/semantic / mixed route and diagnostic contracts, held-out quality separate. All 18 final product gates OPEN. Actual NVDA speech, listening, complete neural inference, final signing and rollback NOT_RUN. No final build/install.


## Поточний цикл — 02.12.2026: receiver 2265b95, відновлення суворого OSD-приймання #1208

- Exact receiver `2265b951c4cb829f445ae18189086bb7ff4c996d`, tree `1256e87211689c4a424d53df572b01605210c811`; donor `c19b61a76c4f27016b39e1287ab61e84c5b4bb4d`; common ancestor `7486a4350b5ad664a4bb080a27ee438352ca0db1`. Complete recursive trees 2903/2905/2924 leaves, no truncation; 35 receiver changes, 9 donor-only changes, 0 divergent paths. Preserve newer FluidSynth, speech normalization, save-all, ASR smoke matrix, translation historical evidence, native academic labels, wheel-license declaration guards, and RES-03 long PCM/RF64/recovery fixtures. No production source replacement.
- DONE: independent [Windows #1208](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46902541407/job/143535780128) log audit: 143 strict successful suites / 5947 PASS; one failed admission (112 passed, 45 skipped, pytest exit 0) for tests/extract/test_res10_orientation_boundary.py. Overall Windows FAIL. [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46902541407/job/143535779562) SUCCESS. Partial suite passes are not promoted to full acceptance. Exact donor: stem inventory 50, stem geometry 332, stem publication authority 15, Office profile 13, Office transients 8, role replay 2, mixed documents 1, real Flite/FFmpeg plus synthetic loopback HTTP 16 PASS. Counts are included in strict totals, not added twice.
- DONE: reproduce missing optional wrapper on exact unchanged source blobs orientation.py `9b669f1a1bdf885328aacb891245072d1a339aac`, test `a36d5809d938dacc21c41214d203b096b6a079ea`. Isolated Linux pytest with an import blocker: 112 PASS / 45 SKIP (16 timeout + 14 threshold + 1 interruption + 2 engine errors + 12 valid limits). Existing real pytesseract 0.3.13, Pillow 12.3.0, same files: 157 PASS, 0 SKIP, 0 FAIL. Command `PYTHONPATH="$PWD/src" python -B -m pytest --noconftest -q -rs tests/extract/test_res10_orientation_boundary.py`. Local contract only; no native Tesseract or multilingual OCR quality claim from this suite.
- CI correction: install pinned pytesseract==0.3.13 (same pin as RES-10 private source qualification), verify import, version and callable entry point before required suites, retain pip check and existing strict rejection of skipped tests. No test removed or bypassed; no product dependency/profile change. New Windows/Linux integration execution NOT_RUN at publication; verify all receipts against exact candidate SHA.
- #99 merged; #152/#173/#199–202 open. All 18 final product gates OPEN. Existing language capability dimensions and acceptance criteria retained below, with no transfer of historical PASS to this candidate. Actual NVDA speech, native device listening, full neural qualification, signed installer/update/rollback NOT_RUN.


## Поточний цикл — 02.12.2026: receiver 7486a43 + приймання #1194

- Exact receiver `7486a4350b5ad664a4bb080a27ee438352ca0db1`, tree `74df253fb09d714d5d0d4d6594b15f8e40358bbd`; donor `0a14f6a8b0788ae5b27d9687c80396b6f464e9e3`, original base `accce43c36fda3e8281847344740462519920e0d`. Complete recursive trees 2888/2895/2903 leaf paths, no truncation; 39 receiver-side changes, no deletion. Of 16 donor changes, five already identical, nine donor-only, two divergent (production.py and test_res04_completed_output_set.py). Preserve receiver's newer typed stem inventory, frame geometry and publication guard plus typed test plan; retain earlier verified output snapshots, directory identity and disk-budget fix. Do not copy the stale donor production file or old SimpleNamespace fixture. New combined acceptance NOT_RUN.
- DONE: independently audited [Windows #1194](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46891832374/job/143497706127) exact `0a14f6a8b0788ae5b27d9687c80396b6f464e9e3`: 136 distinct strict receipts / 5495 PASS, zero failures/skips, exit 0; vault 32, inventory 4, suite admission 3 = 5534 PASS total. SUCCESS. [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46891832374/job/143497706801): 104 strict + 35 vault/inventory + 34 receipt gate + 3 suite admission = 176 PASS, 8 subtests, SUCCESS. Distinct test executions, not a feature count.
- DONE on #1194: 21 added files / 746 PASS: player cancel/queue 466, music/context/stereo 126, semantic/native label/backup/ASR matrix 154. Role replay 2 PASS, 72.41s runner; Flite/FFmpeg plus synthetic loopback HTTP 16 PASS, 188.30s runner; mixed document corpus 1 PASS, 41.62s runner. These are exact donor evidence only. No neural clone, actual NVDA speech, LLM or installed release claim.
- DONE: live historical PR verification: #99 merged; #152/#173/#199–202 open. Current working tree includes newer production and test files for RES-03/04 stems, RES-10 OCR/Office, RES-11 snapshot, RES-12 backup, RES-13 locale, RES-02 Piper. 10 additional full test files in four strict Windows steps; actual selected LibreOffice and managed OCR native gates retain separate prerequisites, POSIX-only legacy-open test not forced into Windows. Do not transfer other parallel workers' test counts.
- Eight language dimensions remain separately recorded: UI UK/EN source/native historical, TTS Flite real and Piper contracts, cloning engine-declared vs real inference/listening, pronunciation protocol vs listening, OCR source/engine, ASR input vs acoustic accuracy, translation source vs real language models, search literal vs semantic quality. All 18 final requirements OPEN; physical devices, actual NVDA, neural language/quality, signing and rollback NOT_RUN. No final compilation/install.

## Поточний цикл — 02.12.2026: receiver accce43 + прийнятий Studio #1164

- База `accce43c36fda3e8281847344740462519920e0d`, дерево `ec606b238835f6dbe9d138e76713cbb3385529dd`, 2888 листків. Повні recursive trees base 2865, donor 2872, current 2888; 45 новіших шляхів робочої гілки та 16 донорських шляхів, 0 перетинів і видалень. Використано точні Git blobs; сторонні незлиті/CI-only кандидати не накладалися.
- **DONE: закрито відтворений тайм-аут role replay на інтегрованому #1164.** [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46881141404/job/143460205845) exact `02fe181f95c77375229c161d7b6d68829ad19765`: 115 strict receipts, 4706 PASS; vault 32, inventory 4, suite-admission 3 = 4745 PASS, SUCCESS. Незмінний ізольований `tests/audio/test_res04_role_render_replay.py` 2/2 (8000/48000 Hz), 131.69s включно з runner, без попереднього 600s timeout. П'ять донорських тестів: budget 20, book provenance 63, completed output 70, inventory 51, native boundaries 84 = 288 PASS. Це підтвердження усунення спостережуваного зависання в цьому середовищі, не універсальний доказ першопричини всіх можливих зависань.
- **DONE:** [Linux exact #1164](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46881141404/job/143460206231): 104 strict + 35 vault/inventory + 34 receipt gate + 3 suite admission = 176 PASS, 8 subtests, SUCCESS. Обидва історичні E2E: mixed corpus 1 PASS, actual Flite/FFmpeg with synthetic local HTTP 16 PASS (305.81s runner). Не переносити PASS на новий SHA. #99 merged; #152/#173/#199–202 відкриті.
- Поточна база вже містить player/queue/converter admission, MusicGen context, FluidSynth CLI isolation, semantic pagination, native label order, ASR input binding, backup snapshot, SBOM changes. Збережено їхні точні blobs; додано 21 нових strict files до Windows integrated workflow: Current player cancellation, command and queue authority (11); Current music context, private configuration and stereo selection (4); Current semantic pagination, native labels and backup identity (6). Linux private ENOSPC та окремі donor native jobs не оголошено повторно виконаними. Новий CI NOT_RUN при створенні коміту.
- Мовні поля: UK/EN UI — source/native historical; TTS — реальний Flite та окремі SAPI/Piper; клонування — контракт окремо від реального inference і слуху; вимова — протокол, слух NOT_RUN; OCR — synthetic/real engine окремо; ASR — byte/input contract окремо від акустичної якості; переклад — source/UI окремо від реальних моделей; пошук — FTS та окремі semantic evidence. 18 кінцевих gates OPEN. NVDA spoken output, physical devices, neural inference quality, final signing and rollback NOT_RUN. Без фінальної збірки та встановлення.

## Поточний цикл — 02.12.2026: receiver 70fff03 + Studio #1135

- База `70fff0315ba8e60c2250511dc1fc552b0c5bbbf4`, дерево `9dc5aaca6e6deb3cbe8e07d69d6fdd2237b46b52`, 2865 листків. Повні recursive trees без truncation: #1141 2859, його база 2857; #1135 2845, його база 2840. Дев'ять шляхів #1141 і сім #1135 незалежні, конфліктів із поточними preimage немає. Production blobs #1135 приймаються без переписування; його CI-only #1136 не переноситься.
- DONE: аудит [Windows #1141](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46871627847/job/143427009563): 109 чистих strict receipts / 4311 PASS, direct vault 32, inventory 4, suite-admission 3 = 4350 PASS; загальний FAIL. Ізольований role replay на 8000 Hz повторно не пройшов: fault-handler 120s показав pathlib.stat та Windows fatal exception: access violation під час діагностики, JUnit відсутній, exit 1. Це не доказ першопричини. [Linux #1141](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46871627847/job/143427009136): 104 strict + 35 vault/inventory + 34 receipt gate + 3 suite admission = 176 PASS, SUCCESS. Exact SHA `702a57edae2f2a2f8fbec40ef4332c43882dcd4c`; не переносити на нову ревізію.
- DONE: незалежно прочитані [Windows #1135](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46871068666/job/143425067069) та [Linux #1135](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46871068666/job/143425066537), обидва checkout exact `b0d3deb76c59b0e23c1de891ea0b9f0728fbef81`, 22 strict files / 617 PASS кожен. Два реальні role replay (8000/48000 Hz) завершились Windows 128.31s, Linux 8.99s. Приймаємо кваліфікований патч budget polling і completed-output/provenance inventory (production.py, book_export.py, п'ять тестів); це обґрунтований кандидат для усунення зависання, не підтвердження причинного зв'язку на #1141. Новий CI запускає усі п'ять файлів та незмінний ізольований role replay зі старим дедлайном. 
- DONE: обидва історичні E2E маршрути зберігають межі доказів: змішані документи → бібліотеки → пошук → цитати на #1126/#1141; реальний Flite/FFmpeg із синтетичним HTTP та voice fixture, не нейронний інференс. #99 merged; #152/#173/#199–202 відкриті, їхні історичні результати не переоцінено. Сторонні CI-only кандидати не інтегровані.
- Мовні поля: UK/EN UI — історичні source/native; TTS — Flite/SAPI, не всі моделі; клонування — контракт, якість NOT_RUN; вимова — Piper protocol, слухова NOT_RUN; OCR — synthetic/real engine окремо; ASR — byte/input contract, акустична NOT_RUN; переклад — source/UI, мовна якість NOT_RUN; пошук — FTS та окремі MiniLM докази. Заявлене покриття не дорівнює виконаному тесту.
- 18/18 кінцевих вимог OPEN. Модулі, точки входу, критерії та незакриті дії у незмінній основній матриці нижче. Для нового дерева source CI NOT_RUN при створенні коміту; фізичні пристрої/NVDA, слухова оцінка, реальний багатомовний інференс, підпис/відкат NOT_RUN. Без фінальної збірки та встановлення.

## Поточний цикл — 02.12.2026: receiver a2eba82

- Base `a2eba8249d22c34c1d67bd76d067a21dd8028d89`, donor #1126 `6aad5cc95950c82c5262ee794444e57e64d8c6f7`, merge base `ce14bccab798dc094b9db83bb513c67b3ec87fc2`. Complete recursive trees: 2825/2857/2827 leaves; 66 receiver changes and seven disjoint donor changes. Retain all receiver production changes.
- DONE: audited [Windows exact job 143391846098](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46861543694/job/143391846098): 108 clean strict suite receipts, 4201 PASS; overall **FAIL**, because `tests/audio/test_res04_role_render_replay.py` did not complete within the existing 600-second per-suite bound at the first 8000-Hz case. No assertion failure, no confirmed root cause; neither of its two cases accepted. Other groups continued. [Linux exact job 143391845424](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46861543694/job/143391845424) SUCCESS, 173 PASS previously reported. All results belong to donor, not this new tree.
- DONE on donor: mixed two-library TXT/PDF/DOCX/EPUB route 1 PASS, exact edition revision 6, underline exports 20, export cancellation 14, preflight 27; global chapter event identity 114, cursor 24, Piper protocol 50, guided plan 21. These are source/synthetic results, not native listening, real Piper inference or full product acceptance. Earlier 18-row module, entry point, criteria and eight-field language ledger below remain intact.
- DONE: reproduced full-suite admission gap in the exact report-policy fragment using actual pytest 9.0.2. A collection hook deselected a failing test and left a passing test; baseline exit 0, fixed exit 1. Seven scenarios / fourteen child processes: normal, mixed hidden, empty notification, reviewed partition path, XFAIL, explicit non-strict XPASS, actual failure. Local fragment only; no full checkout available. Patch scopes deselection rejection to `run_suite`; shared reviewed Windows/POSIX partition caller retains its separate explicit inventory contract. Added two full entrypoint tests and included the existing installed-sync partition regression in both OS CI. Full entrypoint and current candidate CI NOT_RUN at publication.
- Timeout diagnosis: isolate the entire unchanged two-rate real role replay file in its own sequential step; existing 600-second per-suite deadline retained. Enable pytest fault-handler stack output after 120 seconds without making timeouts PASS or removing scenarios. This is diagnostic containment, not a proven production timeout fix. Next: inspect stacks/real replay results, then fix confirmed blocker. All 18 final product gates OPEN. No final build/install, physical NVDA, listening, signing or rollback.

## Попередній цикл — 02.12.2026: exact receiver ce14bcc

- Frozen handoff `ce14bccab798dc094b9db83bb513c67b3ec87fc2`, tree `f4bdb18aef0c20ba9fbed5971358975015587617`; donor #1090 `b63b0849a24fb75295b58959ec94f295a3b15c69`; actual common base `03680c330a39266633f04b2e9aca7485ca5ed121`. Complete recursive trees, no truncation: ancestor 2814, receiver 2825, donor 2816 leaves. 33 receiver-only paths and seven disjoint donor paths; no conflicting leaf. Preserve every receiver production blob and the three qualified donor test-only edits.
- DONE: independently audited [Windows job 143353737190](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46850521360/job/143353737190): 98 distinct strict files, 3756 PASS, 0 FAIL/SKIP, pytest_exit=0 for each; direct vault 32 and inventory 4 PASS, total 3792. [Linux job 143353736760](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46850521360/job/143353736760): five strict files 104 PASS; direct inventory/vault 35 and receipt gate 22 PASS, total 161. Both jobs SUCCESS on donor b63b084. Counts are not cross-OS sums. The two real Flite/FFmpeg and academic source route records retain their own synthetic/model limitations.
- DONE — acceptance defect reproduced using actual pytest 9.0.2: an explicit `@pytest.mark.xfail(strict=False)` test passed unexpectedly, pytest returned 0 even with global strict default, and the previous direct JUnit checker reported 1 PASS, exit 0. XML cannot distinguish this XPASS. New direct mode in the same checker observes pytest reports, follows the existing ci_check.py XFAIL/XPASS policy, rejects skips, collection skips and deselection, clears ambient pytest plugin/options, and still checks separate JUnit receipts. Local isolated exact-source tests: 34/34 PASS (22 previous + 12 new), including explicit non-strict XPASS/XFAIL, failed/passing subtests, empty selection, class selector and poisoned environment. The reproducer now exits 1. Tested gate blob `d74982e20b46c54eb48030cc548d1a88e092f89f`, tested suite blob `6b819517ea98fb11fc08502bca2aa4d52e57fcd2`. No application installation/build or production code change. New Windows/Linux exact-head CI NOT_RUN at publication.
- New Windows scope: 12 current files spanning mixed TXT/PDF/DOCX/EPUB corpus with two libraries, exact edition revision, citation formatting and export preflight/cancellation; global chapter event identity, Unicode cursor, Piper stress and editable guided plan; catalog snapshot and wheel ZIP admission. Mixed corpus uses synthetic originals, not private Carr content; no actual native OCR/Word/Piper model claimed by these additions. Both direct Linux and Windows receipt groups now run the new report policy before independent XML checking.

### 18 вимог — актуальний доказ і незакрита дія

Base for each row: ce14bcc. Executed historical evidence in this table is bound to b63b084, except earlier explicitly linked historical records. The full module/entry point/criteria matrix below is preserved; all final product gates OPEN. The new receiver tests are NOT_RUN until their exact-head CI completes.

| № | Вимога / звичайний вхід | Доказ на донорі | Незакрита дія |
|---|---|---|---|
| 1 | Voice profiles / Studio | OmniVoice contract, OpenVoice PCM 73, VoiceWorkshop 71 | Authorized reusable reference, actual multilingual inference and listening |
| 2 | Reading desk | 16 native voice identity contracts, reader lifecycle | Current Piper stress, actual SAPI/NVDA and pronunciation |
| 3 | Studio narration / batch | 32 production, 6 audio CLI, 16 actual Flite/FFmpeg route | Current chapter IDs/cursor, authorized clone and long production |
| 4 | Studio mixer / recording | Neutral timing 67, PCM and capture settlement | Complete effects, real devices and listening |
| 5 | Local music / Studio | Existing production source route only | Real music inference, rights and sound quality |
| 6 | Assistant / review | 12 edit target, 16 real Flite/FFmpeg with synthetic HTTP | Current guided edit, real local LLM |
| 7 | Transcription | 29 ASR bridge integrity, 31 synthetic input pin tests | Actual ASR/diarization and per-language acoustic quality |
| 8 | Player / converter | Integrated PCM and previous pinned FFmpeg records | All formats/queue/transport and physical device |
| 9 | Translation dialog | 16 lifecycle, 16 dialog; provider source contracts | Local model quality, complete UA/EN workflow |
| 10 | Import/OCR | Office and OCR component suites | Current mixed corpus and native/scanned OCR |
| 11 | Libraries / catalog | 51 retained originals, 26 catalog locale, 40 metadata selection | Current catalog snapshot, mixed scope route, large corpus |
| 12 | Search | 13 SQLite FTS saved query, source relevance contracts | Current mixed-corpus route and held-out MiniLM quality |
| 13 | Academic evidence / citation | 6+4 academic, 5 research E2E; existing citation boundaries | Current exact revision, export/cancel, Word/Zotero |
| 14 | Provider / credentials | 32 native vault, prior HTTP/profile framing | Complete consent/budget/egress, live authorized provider where required |
| 15 | Save All / backup restore | 15 namespace + 29 payload, 161 total Linux | Current recovery on all operations and real data volume |
| 16 | Menus / keyboard | 26 catalog locale + 40 metadata selection, prior native wx | Current native provider/physical keyboard, actual NVDA |
| 17 | Trust/updates | 53 wheel notice, 65 native receipt, 27 Linux download identity; new gate 34 local | Current ZIP admission, actual signed final delivery and rollback |
| 18 | Language qualification | 32 catalog + 9 UI + 8 boundary contracts | Actual per-engine/per-feature language quality |

### Мовні можливості — незалежні декларації та виконання

| Можливість | Декларація | Перевірений доказ / незакрита дія |
|---|---|---|
| Інтерфейс | uk/en | Catalog/metadata source and language UI donor PASS; physical NVDA NOT_RUN |
| TTS | selected installed engine | Flite actual production on donor, 16 voice identity contracts; actual selected SAPI language and Piper quality separate |
| Клонування | authorized profile / engine targets | OmniVoice/OpenVoice/VoiceWorkshop source contracts; full actual multilingual inference/listening NOT_RUN on receiver |
| Вимова | engine/lexicon | Unicode source; current Piper stress NOT_RUN at publication, pronunciation quality separate |
| OCR | installed model | Office/OCR source; each actual OCR language independently |
| ASR | installed model | 29 bridge and 31 fixture pin cases on donor; actual ASR/diarization separate |
| Переклад | local model or authorized optional provider | Source UI/protocol, actual translation quality NOT_RUN |
| Пошук | literal/semantic | SQLite FTS evidence, current mixed corpus NOT_RUN, held-out semantic quality separate |

No current full-platform verdict is inferred from historical tests. Full authorized neural voice→takes→scene→export→restore, physical audio, actual NVDA, final signed package and rollback remain NOT_RUN here.


## Історичний цикл — 02.12.2026: exact receiver 03680c3

- Frozen handoff `03680c330a39266633f04b2e9aca7485ca5ed121`, tree `3b27efe1caaaae7960626eaef23b17f24bb57e38`; donor #1067 `0c3efc2c2381ba971f1ab525c57b93f416f4f34b`; actual common base `161732cb9b39ca8247c7b5e35d2e17b4d5d73f73`. Three complete recursive trees: 2807 / 2814 / 2807 leaves; 18 receiver-only paths, five disjoint donor paths, no conflicts. Preserve every current production blob. New receiver contains final library payload/namespace admission, storage accounting, bilingual catalog and modal selection, native reader evidence and ASR synthetic smoke pins.
- DONE: direct audit [Windows job 143319830485](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46840572518/job/143319830485) at donor: 87 required strict files, 3516 PASS, 0 FAIL/SKIP, each pytest_exit=0; separate vault 32 and inventory 4 PASS, total 3552. [Linux job 143319830752](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46840572518/job/143319830752): 93 strict + 35 direct PASS = 128. Direct inventory has 8 subtests, not added to totals. [Windows artifact](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46840572518/artifacts/15584624788), [Linux artifact](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46840572518/artifacts/15584396305). These counts belong only to #1067. #99 merged; #152/#173/#199–202 open as observed.
- Reproduced actual acceptance gap: direct pytest returns 0 when a required case is skipped; existing 3 direct vault/inventory receipts only checked exit code. Add JUnit admission after each of the Windows and Linux direct receipt groups, reject empty/malformed/missing/nonpassing XML, and set strict default xfail behavior. Local Python 3.13.5 / pytest 9.0.2: 22/22 synthetic regression cases PASS, including actual pytest pass/skip/xfail/strict XPASS/failure/subtest receipts. No product code changes, no final build. Explicit per-test non-strict XPASS not claimed covered by XML alone. New exact-head CI NOT_RUN at publication.
- New Windows strict groups: final payload and namespace, catalog locale and modal selection, reader voice identity, assistant review edit target, synthetic ASR input pins, 135-language catalog/controller and boundary, direct JUnit regression. POSIX storage recheck stays Linux-only (explicit POSIX markers). All new cases distinguish source test from actual local model/NVDA/device execution.

### 18 вимог — актуальний доказ і незакрита дія

Base for each row: 03680c3; historical audited evidence at 0c3efc2. Existing full module / entry point / criteria matrix retained below. Final acceptance for all rows OPEN.

| № | Вимога / звичайний вхід | Доказ на донорі | Незакрита дія |
|---|---|---|---|
| 1 | Voice profiles / Studio | 217 OmniVoice, 73 OpenVoice PCM, 71 VoiceWorkshop cases | Authorized multilingual neural inference and listening |
| 2 | Reading desk | 77 Unicode + 47 preview, prior reader suite | Current voice identity, actual SAPI/NVDA |
| 3 | Studio narration / batch | 16 Flite/FFmpeg real route | Authorized clone, long production and restore |
| 4 | Studio mixer / recording | 64 capture settlement + 2 role replay | All effects, real devices and listening |
| 5 | Local music / Studio | No new neural model evidence | Real music inference and rights |
| 6 | Assistant / review | Real Flite/FFmpeg with synthetic HTTP | Current edit target, real local LLM |
| 7 | Transcription | 29 ASR bridge integrity | Synthetic input pins; actual ASR/diarization quality |
| 8 | Player / converter | PCM/role replay source | Full format/queue/transport and physical device |
| 9 | Translation dialog | Source UI and local provider framing | Real model quality |
| 10 | Import/OCR | Office and OCR component tests | Full mixed/native/scanned input route |
| 11 | Libraries / catalog | 51 retained, 13 FTS + 20 saved binding | Current catalog and final restore |
| 12 | Search | 13 FTS + 22 topic + 16 excerpt cases | Held-out model quality |
| 13 | Academic evidence / citation | 29 Word transport boundary, metadata 46 | Real Word/Zotero, integrated quotation route |
| 14 | Provider / credentials | 119 HTTP framing, 86 direct profile, 32 vault | Full consent/budget/egress and current receipt |
| 15 | Save All / backup restore | 128 Linux total, 6 Windows directory cases | Current final payload/namespace and storage recheck |
| 16 | Menus / keyboard | 38 import tags; current progress 323 prior | Current catalog/metadata modal; actual NVDA |
| 17 | Trust/updates | 65 native receipt, 53 wheel notice, 27 Linux download | Signed final delivery and rollback |
| 18 | Language qualification | Metadata-only contracts; no acoustic evidence | 135-entry catalog/controller tests; actual per-engine/per-feature quality |

### Мовні можливості — незалежні декларації та виконання

| Можливість | Декларація | Перевірений доказ / незакрита дія |
|---|---|---|
| Інтерфейс | uk/en | donor UI tests; new catalog/metadata source NOT_RUN; actual NVDA NOT_RUN |
| TTS | installed engine | actual Flite production on donor; current SAPI identity test NOT_RUN; actual selected SAPI language distinct |
| Клонування | reusable authorized profile / engine targets | PCM source only; authorized multilingual inference/listening NOT_RUN |
| Вимова | engine/lexicon | Unicode/preview source only; pronunciation quality NOT_RUN |
| OCR | installed model | Office/OCR source; each actual OCR language independently |
| ASR | installed model | bridge bytes source; synthetic smoke pins NOT_RUN; real model/diarization separate |
| Переклад | installed local model or authorized optional provider | source UI/protocol, actual translation quality NOT_RUN |
| Пошук | literal/semantic | SQLite FTS and evidence source; held-out semantic quality separate |

No donor result promoted to current product qualification. Full real authorized voice→takes→scene→export→restore and actual NVDA, physical devices, final signing/rollback NOT_RUN. Historical records retained without modification.

## Історичний цикл — 02.12.2026: exact receiver 161732c

- Frozen handoff `161732cb9b39ca8247c7b5e35d2e17b4d5d73f73`; qualified donor #1044 `b7a55c2ac9e83c70f572d4d38012448e14153465`; common ancestor `f1d613f74f8613916c4bcee08c60401f68285b26`. Complete recursive trees (no truncation): ancestor 2781 leaves, receiver 2807, donor 2781. 60 receiver-side paths, five disjoint donor-side paths, zero conflicts or deletions. Retain every current receiver production blob and the three qualified donor test blobs. The receiver advanced during initial audit from 8bba0de to 161732c; the latter includes the current ASR bridge and bridge-integrity changes.
- DONE: independent log audit [Windows job 143291037479](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46831975035/job/143291037479): 67 required files, **2675 PASS**, 0 FAIL, 0 SKIP, exit 0 each; native vault 32 and inventory 4 PASS separately (8 subtests), total **2711**. [Linux job 143291037206](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46831975035/job/143291037206): 51 retained + 3 permissions + 35 vault/inventory + 27 download identity = **116 PASS**, 8 subtests. Evidence belongs solely to donor b7a55c2. The 113 progress reporter cases, 323 total progress/rename cases, 75 preset/PCM cases, 35 wheel-notice cases and 16 Flite/FFmpeg production cases are included, not additive. Actual neural voice inference, hearing, physical keyboard and NVDA are not inferred. #99 merged; #152/#173/#199–202 open as observed.
- NEW source gate: exact checkout identity assertion on both OSes and src tree evidence, four Windows groups (20 additional test files) for speech-copy Unicode and ASR integrity, complete OpenVoice/VoiceWorkshop PCM and recording settlement with actual FFmpeg role replay, SQLite saved-search/citation/import authority, provider framing and native launcher receipt/directory identity. One Linux-only directory replacement gate (strict, no ignored platform skips). No actual ASR inference, actual OpenVoice model, Praat inference, actual Word, physical audio device, or launcher build is claimed by these component tests. Candidate test results NOT_RUN at publication; SHA is the immutable workflow checkout recorded in artifacts. No final application build or install.

### 18 вимог — актуальний доказ і незакрита дія

База кожного рядка — 161732c; підтверджений історичний донор — b7a55c2. Звичайні точки входу, модулі та детальні критерії наведено у збереженій основній матриці нижче. Усі фінальні gate OPEN, виконані підзадачі DONE окремо.

| № | Вимога | Доказ на донорі | Незакрита дія на новій ревізії |
|---|---|---|---|
| 1 | Клонування | 217 profile/PCM cases | OpenVoice/VoiceWorkshop current source; authorized profile + target language neural inference/listening |
| 2 | Читалка | 374 reader cases | Preview/Unicode, actual SAPI/NVDA |
| 3 | Аудіокниги | 16 Flite/FFmpeg route | Current scene/reopen, real cloned takes, long production |
| 4 | Студія | 75 preset/PCM cases, 67 neutral timing | Current capture/role render, actual devices/listening |
| 5 | Музика | Procedural integration only | Real model generation, legal assets and quality |
| 6 | Аудіорежисер | Real Flite/FFmpeg + synthetic HTTP | Real local LLM and manual authority |
| 7 | ASR | New bridge source retained | Current byte identity; acoustic and speaker qualification |
| 8 | Плеєр | PCM reopen cases | Current format/queue/transport and device controls |
| 9 | Переклад | 16 lifecycle plus translation UI cases | Real local models by language and exact meaning |
| 10 | OCR/документи | 15 Office intake + 107 stream cases | Exact mixed/native OCR and current import |
| 11 | Бібліотеки | 51 retained asset cases | Current stored queries, mixed libraries and recovery |
| 12 | Пошук | 30 model-free + 35 metrics cases | Current FTS5, actual model and held-out relevance |
| 13 | Наукове середовище | 15 academic E2E cases | Current citation transport and exact quote, real Office/Zotero |
| 14 | API/дозволи | Native vault 32; 138 delivery/update cases | Current provider framing, consent/budget/no unexpected egress |
| 15 | Збереження | 116 Linux total including retention/security | Current storage identity, full crash/reopen |
| 16 | Доступність | 323 progress/rename cases | Current import locale, all menu/physical keyboard/NVDA |
| 17 | Поставка | 35 wheel notices, 27 Linux download identity | Current receipt and actual signed release/rollback |
| 18 | Мовний каталог | Per-capability contract only | Every claimed engine/language combination requires distinct evidence |

### Мовні можливості — декларація ≠ виконаний тест

| Можливість | Декларація | Поточний доказ / відкрита дія |
|---|---|---|
| Інтерфейс | uk/en | donor progress/rename UI source; current import locale NOT_RUN; NVDA NOT_RUN |
| TTS | installed engine | donor Flite route PASS; current preview NOT_RUN; actual SAPI voice and languages separately |
| Клонування | one authorized reusable profile, engine targets | donor synthetic PCM contract; actual neural multilingual inference/listening NOT_RUN |
| Вимова | engine/lexicon | donor inline code contract; current structure NOT_RUN; pronunciation quality NOT_RUN |
| OCR | installed model | donor Office/OCR source; each real OCR language independently |
| ASR | installed model | current bridge source NOT_RUN; acoustic quality and speaker separation NOT_RUN |
| Переклад | installed local model or authorized optional provider | donor UI source; real model meaning NOT_RUN |
| Пошук | literal/semantic | donor model-free metrics; current FTS NOT_RUN; held-out semantic quality separate |

Historical evidence below is immutable in scope and does not become a current product PASS. Next: exact integrated CI, current ASR/local model qualification, full native keyboard/NVDA and final signing/rollback when product is ready.

## Історичні записи (не поточний HEAD)

## 2026-12-02 — RES-15: завершене Office-приймання та свіжий receiver

### Уточнення source gate до приймання

- Незалежна перевірка тестового оточення: `tests/security/conftest.py` безумовно імпортує `tuf.api.metadata` і `securesystemslib.signer`, але Windows core та sync-test lock не містять цих пакетів. Відтворюваний статичний контракт: trusted-client.lock містить tuf 7.0.1, securesystemslib 1.6.0; cryptography/cffi/pycparser збігаються з core. Додано hash-locked install та import preflight лише для тестового середовища; production lock не змінено.
- [#1005 independent review](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1005#issuecomment-7336091510) на `018c16a8f6b481f9d5612e81091257f572e12f62`, run 46817278281: Linux 81+84 PASS; Windows 79+84 PASS, рівно 2 явні SKIP через нативну заборону зміни відкритого stage. Отже повний `test_res14_download_identity.py` є обов'язковим на Linux, Windows strict gate зберігає `test_res14_update_path_identity.py`; Windows download suite має окремий історичний донорський доказ, нова точна Windows mutation qualification NOT_RUN. Не змінено тестів, політики strict runner чи production. Не називаємо пропуски PASS.
- Попередній receiver `df3e8b20c055cebf352f387ebf21a0cc9e5e3fc9` [Linux 143265333335](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46824268398/job/143265333335) успішний: 51+3+35=89 PASS, 8 підтестів, artifact 15577510479. Нові перевірки trusted-client lock та publication mutation NOT_RUN до одержання нового exact-head CI.


- **DONE (вузьке source-приймання #1006)**: точний SHA `8227bae9beb8389598658c8b18081a4ec374d826`, [Windows 143241589681](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46817167557/job/143241589681), [Linux 143241590111](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46817167557/job/143241590111). Обидва jobs SUCCESS. Незалежний розбір 42 рядків strict runner: 1588 PASS, 0 FAIL, 0 SKIP, 42 pytest_exit=0. Академічний блок 139, переклад/UI 253, production/restore 151, reader 374, assistant/Office/OCR 658, installer 13. Окремо vault 32 та inventory 4 PASS (8 підтестів); разом 1624 Windows-виконання. Реальний `tests/catalog/test_office_intake.py::test_real_generated_office` PASSED, весь файл 15/15, попередній SKIP усунуто без послаблення gate. Linux 54+35=89 PASS, 8 підтестів. Артефакти [Windows 15573418105](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46817167557/artifacts/15573418105), [Linux 15574166217](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46817167557/artifacts/15574166217). Це не повторний тест нової ревізії.
- Frozen receiver `c0f60d2fce508591bd9cf86a1da9a4a1bcd0b02c`, дерево `d8e850631af5d50c45218da903568f9de3d2640c`. Спільний предок `317a94c0a26774c38396d636af207377be68f816`. Повні три recursive trees (truncated=false): 2739 / 2760 / 2739 листків (ancestor/receiver/donor); 42 receiver-only paths, 4 donor paths, нуль перетинів. Збережено новий OmniVoice, scan_pages, pending_backup, federated_search/search_labels, update/download/delivery та license/SBOM admission. #99 merged; #152/#173/#199–202 відкриті, їхні історичні implementation-и не накладати механічно. Переносимо рівно два донорські тести з #1006, матрицю та workflow; production-модулі не замінюємо.
- Нове суворе source-приймання: voice-receiver, restore-search-receiver, delivery-receiver, real-studio. Flite та FFmpeg фактичні, HTTP сервер синтетичний і numeric loopback лише для чинного allowlisted suite; це НЕ реальний LLM, OmniVoice inference, слухова оцінка чи NVDA. POSIX-only silence swap лишається у спеціалізованій RES-01 кваліфікації, не маскуємо його Windows SKIP. Source CI нового SHA NOT_RUN до одержання журналів. Фінальні 18/18 OPEN; усі основні критерії/точки входу та історичні мовні докази залишені нижче. Повна мовна кваліфікація, реальний дозволений клон, фактичне озвучення NVDA, фізична клавіатура, фінальний підпис/відкат NOT_RUN. Без фінальної збірки та встановлення.

## 2026-12-02 — RES-15: звірення #993 зі свіжим handoff та виправлення суворого CI

- Frozen handoff `317a94c0a26774c38396d636af207377be68f816`, tree `6d22401b092c09824fdc19cabc16941a9f6d1355`; donor #993 `858bab8adf2591f5310126f689ac2ccb2b09388d`, tree `5ae5d28cde9b5729a419480492a897713743540d`; actual merge base `50031cc2fa12b8adc9a4583b6d7cfc37ef7c4a91`, tree `42be2a9d0dfed9f7ea5865b18c05369506731f16`. All 3 recursive tree responses complete, 2495 / 2739 / 2505 leaves; 2425 unchanged, 21 same changes, 286 fresh-only paths, four donor-only paths, three contextual conflicts. #957 merged; #997 merged; #998 independently open. No source module replacement needed versus frozen handoff.
- Three conflicts retain the stronger fresh tests: test_install_bytecode.py `60c479989a5aef28224f196b09d241889385ade6` includes actual metadata-only fixture wheel, exact LF lock and pip-check stage; test_windows_bundle.py `9af68d2c2729dbdb54dab35c98919b9ec8fd06a3` retains all donor SBOM tests and generated lock admission; test_res06_final_review_admission.py `4a1f522cc9912c08ef5701a9c88d1454ddcf81b1` asserts exact cancelled callback rather than ANY. Product assistant_dialog.py is byte-identical across the two parents. Carry donor production source mutation test and reader fake control GetLastPosition regression. No deletions versus handoff.
- Independent direct log audit [Windows job 143222023906](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46811333282/job/143222023906) binds checkout to #993 SHA. Academic 139 PASS; translation/UI 253 PASS; production/recovery 151 PASS; reader 374 PASS; assistant/office/OCR 657 PASS, 1 SKIP; combined strict 1574 PASS, 0 assertion FAIL, 1 SKIP. Separate vault 32 PASS and inventory 4 PASS / 8 subtests. Overall Windows CI FAIL: strict runner correctly rejects a skipped required suite, `tests/catalog/test_office_intake.py::test_real_generated_office`; pytest exit 0 but strict exit 1. Logs install python-docx 1.2.0, both lock files omit openpyxl; test imports openpyxl via importorskip, declared only in pyproject test extra. This is a test-environment admission gap, not evidence of an Office runtime defect. Keep skip policy; add pinned openpyxl 3.1.5 and et-xmlfile 2.0.0 (source tests only), import/version preflight, and rerun. [Linux job 143222023567](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46811333282/job/143222023567) success: 89 PASS / 8 subtests on #993 only.
- This composition changes exactly two test blobs, the single matrix and the RES15 workflow against frozen fresh HEAD. New integrated execution NOT_RUN at commit creation. Windows source CI includes the exact installer fixture tests, no final app installation/build. All 18 final requirements OPEN; do not transfer the historical counts to the new SHA. Full real authorized voice, all languages, listening, physical input and actual NVDA, final signed delivery and rollback NOT_RUN.

Дата звірення: 2026-12-02.
Робочий frozen HEAD: `ebae42e8af6c9396f32e48bf8732b662bfe62b8e`.
Інтеграційні вхідні ревізії: #957 `50031cc2fa12b8adc9a4583b6d7cfc37ef7c4a91`; #939 `a6b9328966ca925d2840ffad3b0dcf5b567a185e`.
Статус: **#971 exact-head source/native PASS; нова frozen-композиція CI NOT_RUN; фінальні 18/18 напрямів OPEN.** Докази нижче залишаються прив'язаними до власних SHA.

## 2026-12-02 — exact-head qualification of #971 and fresh handoff reconciliation

**DONE (bounded test scope)** at `865c879501f003e79b730bf97f7f421eacbf1373`, tree `2d19f2b859c6b0729bd42a5fe004fb994536c4ae`. Direct job logs confirm:
- [46803894206](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46803894206) Windows job 143196935522: 28 strict full suites plus 2 pytest invocations; 953 passed, 29 subtests, no failing steps. Includes actual pinned FFmpeg, synthetic production, live reader Flite and native Windows credential roundtrip. Linux job 143196935145: 89 passed, 8 subtests; exit 0. Artifacts 15568160989 and 15567053345.
- [46803942030](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46803942030) Windows job 143197098203: logged JSON canonical_runner_exit=0, 41 suites / 2246 PASS / 0 FAIL / 0 SKIP; 542 native wx checks and 46 native backup checks, all PASS; pinned OCR, audio runtime and optional code-only spelling verified; tracked checkout clean, no application installed. Artifact 15567568031. These suites overlap with the separate source run; do not sum them as unique tests.
- Synthetic document/source/citation and production/backup tests passed at that SHA; real authorized profile → takes → scene → export → recovery, installed final application, physical keyboard and actual NVDA, listening, full language quality and commercial signature/rollback are still NOT_RUN.
- Interface EN/UK has native evidence on 865c879; TTS has Flite source evidence; OCR has real pinned runtime. Cloning, pronunciation, ASR, translation and search keep their distinct historical declaration/execution fields below; no new model quality claim.

Frozen start HEAD `50c9fc8af8d7815b4ccbf839c550c53ae6ed46cc` advanced 7 commits/21 paths from ebae42e. Every path compared by exact blob identity: 13 fresh-only, 2 equal, 6 conflicts (llm.py, assistant_dialog.py, office_archive.py, ocr_process.py, test_res06_local_envelope_budget.py, test_res06_prompt_studio_contract.py). Fresh ZIP full stream and file-backed bounded OCR diagnostic execution replace only their weaker receiver versions, preserving all new exact test paths. In llm.py adopt finite float, UTF-8 envelope, scalar validation and exact prompt example; preserve shared gateway budget and cancellation/current-profile/service.review boundaries. In assistant_dialog.py preserve studio handoff, saved-job revalidation and worker/cancellation guards while adding session-only original goal, bilingual fidelity review, final review projection before Run/Schedule admission and a second owner check. Preserve candidate service.review in prompt test, add donor cases; adapt final-review harness for existing cancelled keyword. Both local-envelope test versions differ only by added strict encoding/float cases; take stronger donor. #957 bytecode fixture changed text write to exact LF bytes at 55fa284; take that bounded fixture. No claims of new runtime PASS before exact-head CI.

During reconciliation handoff advanced again to `aae0627f21c1ddcab7f4e5a2e4c84a4ed19dfab3` (ASR/RES-14 acceptance); #957 advanced to `49cad74cc02f9bcdacf1e0180dc4154c98af3eff`. Those later changes are **not included** in the frozen composition; reconcile before merge, no force push or old-tree replacement of handoff. New candidate source CI includes 13 assistant/office/OCR regression suites in addition to prior scope. All 18 final gates remain OPEN. This is one existing matrix, not a second authority.

## 2026-12-02 — об'єднання #957, #939 та прийнятого #959

- Concurrent head advance b4c75a1→50031cc reconciled: 18 changed paths, including new acceptance receipts, shared literal-index implementation and tests. Preserve every newer receiver path except the explicitly composed workflow; no stale overwrite. New candidate uses 50031cc as the frozen receiver. The 2244/542/46 receipt at d023ac4 was independently read from logged-qualification-result.json; not inherited by 50031cc.

- #940 вже merged: `dffcd1afb21257466071ac42631ad54038417b82`; #959 merged у frozen HEAD. [#940 Windows run 46794508506](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46794508506) success: donor scope 1773 source PASS / 286 native wx checks, exact source 76eb8c7fd2f483347a336024bc3057f0af2e48f6; ручний NVDA не підтверджено. #99 merged у carr-library; #152/#173/#199–202 відкриті.
- #939 exact source `a6b9328966ca925d2840ffad3b0dcf5b567a185e`: [run 46796068730](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46796068730), Windows job 143170360250: 28/28 full suites, 852 PASS, 0 FAIL/SKIP, all pytest exit 0. Academic 139, Translation/UI 211, Production/restore 144 (including neutral timing 67), Reader 358 (including inline code 15). Linux job 143170359837: 51+3 PASS, no fail/skip. Artifact IDs 15564164500 and 15564720171. 51 repeated cross-OS cases are not distinct cases. Rechecked actual job logs this run.
- #957 [run 46799049061](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46799049061), job 143180456729 success: exact tested source d023ac447c58496088404b4a4f791eadbdd774e4 / tree 3ae78bca9771e7f8ce4a1909720a2526a9f73143; 41 suites / 2244 PASS, no fail/skip, 542 native wx checks, 46 native backup checks per donor receipt. No inheritance onto its later head or this composition. Native checks use synthetic local inputs; installed/NVDA NOT_RUN.
- #959 [run 46801818195](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46801818195) exact tested source 357de82e20ba129a1c9a6beb99d9f552eb5d04cc: Linux job 143189887687 / Windows job 143189887465 each 31 vault + 4 inventory cases PASS (8 subtests); Windows additional 1 native Credential Manager roundtrip PASS. Same 35 cross-OS cases not summed. Source evidence, not signed delivery.
- Initial #957 b4c75a1 full recursive nontruncated Git trees (path/type/mode/blob) compared: common dffcd1a 1737 leaves; frozen base 1739; #957 2486. Fresh-only 3 paths, same 2 (both SBOM graphs), 1 collision providers.py. #939 predecessor f38ad58 2275 and head 2278 leaves; receiver #957 vs that predecessor contains 6 donor-only paths, 1 identical test and 4 collisions. Receiver already contains exact neutral_timing_effect and its processing/completion key behavior; do not overwrite stronger resample/cancellation logic.
- Vault collision: copy only exact _target/put/get method interval from fresh base, after equality of #957 interval with dffcd1a preimage. Preserve receiver's other provider/translation behavior. Test fixture: retain #957 real exceptional-path lease failure test; add donor #939 caught-denial/unchanged-output scenario as separate test. Reader fixture adds missing GetLastPosition without replacing other controls. The initial #939 inline-code and POSIX-only changes are present in the newer #957; preserve its stronger bounded/cancellable backtick index and expanded tests, plus all newer provider transport, playback, backup and evidence paths. Both SBOM blobs from #957 already equal frozen base. All exact runtime regressions on newly composed tree require new observation.
- CI: reuse #939 branch-scoped source-only workflow, add exact vault admission/inventory and native Windows credential roundtrip with current source. #957 native 41-suite contract must be repeated separately on the new exact commit; no product build/installation.
- Integrated academic path: donor native retained source search/context/copy PASS at d023ac4, source e2e at a6b9328 PASS; full current import→library→search→quote NOT_RUN. Integrated production path: a6b9328 32 production, 6 CLI, 9 integrity, 28 project backup, 2 audio backup, 67 neutral timing PASS; actual authorized neural profile→takes→scene→export→restore on new head NOT_RUN. Historical authorized/synthetic OmniVoice run remains bound to its own SHA. MP3 gapless full qualification, physical devices, keyboard, actual NVDA, language quality, rights, signed update and rollback remain OPEN.

### Поточні ділянки доказів (18/18 фінальні OPEN)
Усі рядки мають спільний frozen base `ebae42e8af6c9396f32e48bf8732b662bfe62b8e`; наведені докази є історичними exact-source observations, не результатом нового кандидата. Розгорнута матриця з модулями й критеріями нижче збережена.

| № | Напрям / звичайний вхід | Доказ за власним SHA | Незакритий критерій |
|---|---|---|---|
| 1 | Voice profiles / Studio voice selector | #940 188 source + 86 native voice UI (підмножини donor counts) | Authorized multilingual inference, reference transfer, listening |
| 2 | Reading desk / TTS | #939 reader 358 incl. 15 code spans + 2 Flite | Actual SAPI/Piper and NVDA, pronunciation |
| 3 | Studio / narration batches | #939 production/CLI, synthetic PCM | Actual profile→takes→long scene→export→restore |
| 4 | Studio / mixer | #939 neutral timing 67, native FFmpeg | All effects/devices, measured mix, listening |
| 5 | Local music generation / Studio | Existing historical source contracts, no new music execution | Real ACE-Step/MusicGen, lawful assets, long quality |
| 6 | Local audio director / assistant | Existing typed plan contracts, no new LLM run | Actual local model, approval and full execution |
| 7 | Transcription dialog | #957 source dialog suite, no new inference | Whisper mixed-language, speakers and timestamps |
| 8 | Player / converter | #939 source FFmpeg production tests only | Exact gapless/seek across formats, real device |
| 9 | Translation dialog | #939 source UI/projection 211 (mixed group) | Local model translation, actual quality |
| 10 | Import/OCR | #940 actual pinned Tesseract / source suite | Mixed sources, varied OCR quality and current integration |
| 11 | Libraries / import center | #957 native local retained library; #939 source | Full user corpus and current restore |
| 12 | Search / SearchPanel and Desktop | #957 native source context / literal search | Current held-out semantic quality |
| 13 | Academic evidence / context / citation | #957 native copy; #939 academic 139 | Full integrated route, live Word/Zotero |
| 14 | Provider profiles / credential settings | #959 31 vault, 1 actual Windows roundtrip | Current integrated vault/egress/consent/budget |
| 15 | Save All / backup restore | #957 native 46; #939 Linux54 | Full crash/ENOSPC/media/job graph |
| 16 | Menus and keyboard commands | #957 542 native wx, no physical NVDA | All menu paths, keyboard, actual NVDA |
| 17 | Trust/updates / delivery | #959 4 inventory + 8 subtests | Rights, exact signed installer/update/rollback |
| 18 | Language qualification matrix | Historical declarations and scoped tests | Each language/engine/capability independently qualified |

### Мовні поля
| Capability | Declared | Executed evidence (historical) | Current full gate |
|---|---|---|---|
| Interface | uk/en release | #940/#957 native wx EN/UK | OPEN physical keyboard/NVDA |
| TTS | Installed voice languages | #939 Flite source cases | NOT_RUN full language qualification |
| Cloning | Installed local engine declared targets; one authorized profile | Earlier synthetic OmniVoice UA/EN scene (own SHA) | NOT_RUN new acoustic and listening |
| Pronunciation | Language-specific rules/dictionaries | #939 inline-code 15, source not listening | NOT_RUN spoken quality |
| OCR | Pinned installed traineddata | #940 real Tesseract source | NOT_RUN full per-language quality |
| ASR | Selected Whisper model | #957 dialog source only | NOT_RUN inference/DER |
| Translation | Installed engine and provider declared pairs | #939 source UI | NOT_RUN real model quality |
| Search | Literal independent of locale; installed semantic model declarations | #957 native literal, #898 historical MiniLM | NOT_RUN full current relevance |
135 canonical catalog identities are a qualification target, not a restriction on local engine language coverage.

### Історичний заголовок #939 (до цієї композиції)
Дата звірення: 2026-12-02 local.
Робочий HEAD: `6a400ab3c7742ca0dba66327ba36ed8be16e1172`.
Інтеграційний кандидат source+test: `eeec2ba01e1b672c674fd07c0e1a72650055cb31`, Git tree `08375e735e6a5ded3c537ff1801085e7b29d525b`.
Статус: **структурна композиція PASS; ізольована регресія 16 PASS; фінальні 18/18 напрямів OPEN.** Кожен історичний доказ нижче належить лише своєму SHA.



## 2026-12-02 — виправлена інтеграційна перевірка та вузька композиція #912/#937

- **PASS on exact predecessor `7a09d116551a2a1dfe52b2d3ce0d12117d3cd0c4`**, tree `2b2a35b023a4fe34c35ca6707b2d8d4691d74b89`: [run 46795276183](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46795276183), Windows job 143167734035, 26/26 files, 770 PASS / 0 FAIL / 0 SKIP; Academic 139, Translation/UI 211, Production/restore 77, Reader 343. Linux job 143167734343, 2/2 files, 51 portable retained-source cases + 3 POSIX permission cases, all PASS; 54 executions, no failure or skip. The 51 cross-OS executions are not distinct cases. All strict runner invocations returned 0. Real pinned FFmpeg and Flite within source tests; no installed GUI, physical keyboard, actual NVDA or full release qualification.
- #937 donor `631bca631f14a858f7677f7766ea437a43beca22` exact Windows source [run 46794376621](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46794376621), job 143164685614: `python scripts/ci_check.py tests/audio/test_res04_neutral_timing.py` 67 PASS, no fail/skip, exit 0. Donor evidence, not merged-revision evidence.
- Compose only #937 neutral tempo/pitch effects and role-dependent completion/processing keys, preserving this candidate's loudness, denoise and short-voice resampling cache identities. Copy exact donor regression blob `2786b4a0b2b70cf244fa6a693a84d9f34503f985`. #912 applies only the equal-delimiter regex hunk to candidate preimage `b20089694c61d64ba990d0cdfd42dead12c7f712`, yielding `b07e23c86d3e1355bcb6481a7b23a2fdb6139d43`; donor whole-file substitution rejected by compare (3 insertions, 30 deletions), preserving unrelated candidate normalization fixes. Exact regression blob `9902441a3df236c6b5d1d5a6d8f6d7c0a57e40c5`. No wholesale branch merge; both donor tests added to required source CI.
- #940 exact head `76eb8c7fd2f483347a336024bc3057f0af2e48f6`: 31 paths vs handoff, 1 already identical, 24 clean, 6 overlapping conflicts: extract/ocr_regions.py, extract/ocr_runtime.py, extract/page_ocr.py, ui/voice_profiles.py, tests/extract/test_runtime_identity.py, tests/extract/test_res10_region_inventory.py. Preserve both sides; no blind overwrite. #941 CI-only not merged.
- New composed tree after this predecessor: integrated test results NOT_RUN at authoring; only subsequent exact-SHA workflow evidence qualifies. 18 final requirements remain OPEN.

## 2026-12-02 — незалежна звірка термінального Windows source CI #939

- Свіжий handoff HEAD: `6a400ab3c7742ca0dba66327ba36ed8be16e1172`. Попередній точний інтеграційний кандидат `f38ad58693bcaeac17c513ff0ecd89fcbc5cb635`. [Windows run 46788648866](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46788648866), job 143145092411, terminal FAILURE; source checkout, dependency preparation, native FFmpeg pin validation and artifact upload succeeded.
- 26 required whole files: 21 PASS, 5 nonpassing. JUnit totals 762 PASS, 4 errors/failures (including 1 collection error), 3 SKIP. No transfer of these counts to the corrected source.
- Academic: 134 PASS, 1 collection error, 3 POSIX skips. Translation/UI: 210 PASS, 1 failure. Production/restore: 76 PASS, 1 failure. Reader: 342 PASS, 1 failure. Each group returned strict exit 1. Six academic literal/source cases, four additional academic cases, two actual Flite reader cases, 32 production, 28 project backup and 2 audio backup cases passed on this exact revision, not a full native application route. Translation lifecycle regression file independently 16/16 PASS in this full source CI.
- Root-cause classification: (1) missing reportlab in source CI, affecting collection of research_workflows and one federated_search preview case; (2) three explicit POSIX-only permissions cases, wrongly admitted to mandatory Windows strict runner; (3) Windows native payload lease correctly refuses a conflicting write, while the production-integrity fixture expects POSIX mutation detection; (4) simulated reader control lacks GetLastPosition required by the existing native-offset validation. No product-defect claim is made from these four fixture/admission issues.
- Candidate corrections: reuse reportlab==4.4.9 (existing canonical CI pin); separate all three actual POSIX permission cases into dedicated Linux source file and strict CI, keeping other 51 recovery cases on Windows; exercise Windows deny-write, exact output geometry and post-release writability in the existing production-integrity test while preserving POSIX mutation/nonpublication assertion; extend synthetic reader control with GetLastPosition. No production runtime module changed; no relaxation of the shared strict test runner. Corrected exact source replay NOT_RUN at authoring.
- #940 already owns the bounded managed-voice/search/OCR reconciliation on the current handoff; avoid duplicating its 31 paths. #894 merged into a different integration branch (not handoff); #937 retains the independent identity timing patch; #941 is CI-only DO NOT MERGE. #912 remains narrow pending donor. #99 merged to canonical, #152/#173/#199–202 remain open. No broad replacement.
- All 18 final gates remain OPEN. Actual complete application routes, physical keyboard/NVDA, voice inference/listening and signed rollback NOT_RUN for this integration candidate. No final application build or install requested or run by this lane.

## Цикл RES-15 — інтеграція прийнятих RES-11 / RES-13 із #909

- #898 merged, merge `2488e9ffdd18bf476d99ffc4e865dd6bcda74c6c`; #921 merged, merge `6a400ab3c7742ca0dba66327ba36ed8be16e1172`. #99 merged; #152/#173/#199–202 відкриті. #894 (OCR) `eb8fe4c4e7467ef4abbc2c5fc1a7228edac001e9` залишається окремим донором; #912 також не накладено. Не переносити PASS між SHA.
- Три повні recursive trees без truncation: спільний предок c4c53de — 1453 листки, fresh 6a400ab — 1639, #909 6c78bbd — 2139. Об'єднання 2273: 1114 незмінних у всіх, 148 лише fresh, 916 лише #909, 77 однакових змін, 18 конфліктів. Два батьки `55a8646b6e9a71745489210c6cd50183bab216ad`; tree `71760855713e7e461064083aca2f96a480aa249c`. Звірено всі 2273 path/type/mode/blob; 165 змінених шляхів проти #909; нуль поза carr-library відносно #909. Структурна перевірка, не повний runtime.
- 15 конфліктів прийнято з fresh: scripts/evaluate_retrieval.py; research/evidence_export.py, notebook_search.py, topic_tree.py; semantic.py; ui/federated_search.py, search_labels.py, search_model.py, search_panel.py; tests/ingest/test_retained_assets_recovery.py; tests/research/test_saved_evidence_read_bounds.py; tests/search/test_res11_model_free_evaluation.py, test_res11_retrieval_metrics.py; tests/ui/test_federated_search.py, test_search_panel_accessibility.py. Збережено суворі bounded SQL/identity/semantic mask, raw source/citation checks, ізольований recovery, UA/EN та точні IDs тестів.
- 16-й конфлікт: desktop_app.py — точний кандидат #909 з обома fresh verified/reason полями й інтегрованими lifecycle guards. 17-й: translation_dialog.py — fresh locale + guarded begin/terminal callback та exact library/saved-job load, rate reset/approval invalidation. 18-й: WORK_STATUS_UK.md — fresh приймання + #901 секція; blob `449b50a5b493d06e2ba487f4dfb619f9a6eeb7d1`.
- Незалежно відтворено reentry після ShowModal: busy/closed dialog продовжував завантаження saved job, а GetSelection викликався двічі. Виправлення `eeec2ba01e1b672c674fd07c0e1a72650055cb31`: decision один раз, busy/alive перевіряються до читання selection, selection один раз, library authority збережено. Production blob `53773c6b6a4c39c37db42b6bfdd9353cc7f07d7a`; новий tests/ui/test_res15_translation_lifecycle.py blob `5530166bd2048feb1644a3abd3a915109dbcd024`; readback підтверджено. 16 AST-extracted synthetic tests: before 13 PASS/3 FAIL, after 16 PASS/0 FAIL. Python 3.13.5, exact begin/jobs excerpts (length+FNV-1a32 4580 combined before; per-function 1716/585735fd + 2864/440de94b, after 4706/a1133a6a); local test Git blob matches published. Команди з /mnt/data/res15-translation-convergence: RES15_TRANSLATION_SOURCE="$PWD/merged.py" python -m pytest -q test_res15_translation_lifecycle.py (exit 1); RES15_TRANSLATION_SOURCE="$PWD/fixed.py" python -m pytest -q test_res15_translation_lifecycle.py (exit 0). Mock controls/service/worker, не native wx, не реальний переклад.
- #898 donor: 165 files, 4230 distinct source cases (4215 Linux + 8 short IDs + 7 native wx); 73 окремі supplemental Linux (19 backup, 54 retained originals). Windows jobs [46780068606](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46780068606), [46782459181](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46782459181) completed success за API. Counts з донорського звіту, Windows не додавати повторно. Exact runtime f19b972746878af79184a3242572f88f0bf88fe3; test-only 2b8a692a21c2128a5e187e46dc77e8cfd3c697ea. MiniLM CPU, recall@5 53/54, 12/18 answer-negative queries retrieved results; answer support NOT_DECIDED. #921 donor: [RES13_UI_COMPLETION_20261202_UK.md](RES13_UI_COMPLETION_20261202_UK.md), code 3152272f3807c322695f36ca61f24bdd40e5284a, 14 strict suites 445 PASS each on Linux/Windows (same cases), 46 native wx translation/bibliography checks. Не весь UI/NVDA.
- #909 exact source [Studio CI 46779101295](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46779101295) success (native FFmpeg, selected Studio/recording/DSP/cache/dialog checks). #894 exact source [reader CI 46786535009](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46786535009) success (Flite, SAPI PCM, native reader); ці результати не підтверджують combined tree.
- Новий source-only workflow на окремій гілці: pinned Windows dependency locks та FFmpeg verified archive, source import assertion, чинний ci_check.py. Ніякої збірки/інсталяції застосунку. Новий повний runtime NOT_RUN при записі; direct git ls-remote exit 128 (DNS). Окремі академічний/production/reader/translation/restore suite groups. Не вважати заплановане виконаним.

### Актуалізація 18 вимог (база кожного рядка — 6a400ab; критерії та звичайні входи у незмінній основній матриці нижче)

| № | Стан цього циклу | Незакрита дія |
|---|---|---|
| 1 | SOURCE PRESERVED, новий inference NOT_RUN | Дозволений профіль, усі заявлені доступні мови, слухова якість |
| 2 | SOURCE PRESERVED; #894 reader donor PASS | Поточні SAPI/Flite/вимова/NVDA |
| 3 | SOURCE PRESERVED | Дублі→сцена→експорт→відновлення |
| 4 | #909 native Studio donor PASS | Поточні DSP, фізичний пристрій, слухова оцінка |
| 5 | SOURCE PRESERVED | Локальна музика/ефекти, якість |
| 6 | SOURCE PRESERVED | Реальний локальний режисер та підтвердження дій |
| 7 | SOURCE PRESERVED | ASR, різні мовці, таймінг |
| 8 | SOURCE PRESERVED | Різні формати, MP3 gapless і навігація |
| 9 | SOURCE COMPOSED + 16 isolated PASS | Повний UI, real local translation |
| 10 | #894 окремий кандидат; не merged | OCR матеріали та source geometry |
| 11 | #898 exact source scope integrated | Повна бібліотечна інтеграція на новому SHA |
| 12 | #898 retrieval donor PASS, quality NOT_DECIDED | Held-out/negative queries, фактологічна підтримка |
| 13 | #898 raw citation + #921 UI source composed | Документ→бібліотека→пошук→цитата, Word/Zotero |
| 14 | Translation ownership/consent guards preserved | Реальний vault/egress/ledger |
| 15 | #898 supplemental recovery donor PASS | Повний restore graph на новому SHA |
| 16 | #921 locale/native wx donor PASS, source composed | Усі меню, Alt, фізична клавіатура, NVDA |
| 17 | SOURCE PRESERVED | Права, підпис релізу, оновлення, відкат |
| 18 | Декларації збережені, нова мовна кваліфікація NOT_RUN | Всі окремі capability fields |

### Мовна кваліфікація — цей цикл

| Можливість | Декларація | Виконаний доказ / межа |
|---|---|---|
| Інтерфейс | UK/EN першого релізу | #921 46 native wx checks двох діалогів; не всі меню/NVDA |
| TTS | За каталогом рушія | #894 donor Flite/SAPI PCM; combined/multilingual NOT_RUN |
| Клонування | Один дозволений профіль, мови рушія | Новий real inference/listening NOT_RUN |
| Вимова | За конкретним рушієм/словником | Новий real evaluation NOT_RUN |
| OCR | За конкретною моделлю | #894 окремий донор, новий OCR NOT_RUN |
| ASR | За конкретною моделлю | Новий ASR NOT_RUN |
| Переклад | Локальна модель/провайдер | 16 isolated UI tests; не мовна якість |
| Пошук | Лексичний та локальний MiniLM | #898 donor real CPU retrieval, answer support NOT_DECIDED |

135 записів каталогу ≠ 135 кваліфікованих мов. Фінальні 18/18 OPEN. Поточні наскрізні маршрути, нативний Windows/NVDA, слухова оцінка, реальний багатомовний inference, підпис і відкат NOT_RUN. Наступні три незалежні дії: (1) exact source CI обох маршрутів та translation/reader; (2) контекстно звірити #894 OCR і #912; (3) MP3 gapless та незалежне native/NVDA приймання без release install.

## Історичний заголовок попереднього циклу (не поточний SHA)

Дата звірення: 2026-12-02 local.
Робочий HEAD: `c4c53ded17a822b65a777a880f8b980758d104d4`.
Інтеграційний кандидат source: `976a5348b30e0cf7e9a064bcb9099ff3eaffa725`, Git tree `6b9730d1cdaaca8fd53e055682fce6315f591f5d`.
Статус: **структурна звірка PASS; нові функціональні тести NOT_RUN; 18/18 напрямів залишаються OPEN**.

## Цикл RES-15 — узгодження Pause, завершення та відкладеного відтворення

- Два батьки source: поточний handoff і `ce578f947e0d279623a2baaf02501dc501743751` (#887, включно з #906 та #901); спільний предок `cd79a68cb738df8bef50d9c039be424cb25c9f7f`. Повні три дерева без truncation: рівно шість змін handoff, п'ять без перетину та одна в live_reading.py. Перевірено кінцеве дерево: 2139 листків, лише сім змін проти інтеграційного кандидата.
- Точні blobs handoff: reading_desk.py `113a28ee550840a5b42bea223ea48488ace8b709`, test_live_reading.py `6796e16100dd2f8c8c36bdae0ce212032b5fb0b8`, test_reader_command_dispatch.py `be71b82f49dd9f1cf13cf9e511a983229c240019`, test_live_reader_flite.py `8c3cee42eacce133ab13dd3993fbb94377788299`.
- Конфлікт live_reading.py: результат `a3dad9443a6bd2a182f80ab198b6e4ce75301bff`. Збережено ідентичність сесії/фрагмента, stop/close/cleanup guards, checkpoint і транспорт інтеграційної гілки; перенесено Pause intent, відмову Resume, збереження підготовленого фрагмента та скидання intent. Відкладене відтворення додатково перевіряє pause_requested. test_res02_reader_lifecycle.py включає окремий стан pause_requested; виконання NOT_RUN.
- Збережено source-only Windows workflow handoff; додано до strict selection lifecycle, live transport, Flite E2E. Команда в carr-library: python -B scripts/ci_check.py --jobs 2 tests/audio/test_engines.py tests/ui/test_live_reading.py tests/ui/test_reading_desk_actions.py tests/ui/test_reader_command_dispatch.py tests/reader/test_res02_reader_lifecycle.py tests/reader/test_res02_live_transport.py tests/e2e/test_live_reader_flite.py. Новий результат NOT_RUN на момент запису. Прямий checkout недоступний (DNS GitHub), Git API доступний. Фінальну програму не збирали й не встановлювали.
- Попередній донор handoff: 129 source/E2E, 115 strict і 31 native SAPI/wx за описом коміту та [run 46774649575](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46774649575); #906 [run 46777080510](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46777080510). #901: 1034 Windows source, 29 native clip, 152 effects за описом коміту. Це не PASS нового SHA.
- #894 OCR та #898 research мають власні донорські тести й окремі бази; не включені автоматично. #99 merged; #152/#173/#199–202 відкриті, історичні докази не переносяться. Обидва наскрізні маршрути треба повторити на новому SHA: попередні 15 academic + 38 production на e9816ea не є доказом нового складу. Реальне озвучення NVDA, реальний inference за мовами, слухова якість, підпис і відкат NOT_RUN. Збережено розділення декларації мовної підтримки та виконаного тесту; 135 записів каталогу не означають 135 кваліфікованих мов.
- Незалежні дії: strict reader CI; контекстне звірення #894/#898; обидва E2E та окрема перевірка MP3 gapless. Усі історичні рядки матриці нижче збережено.

### Локальна ізольована перевірка відкладеного відтворення

Точний текст методу play із ce578f9 та 976a534 отримано через Git API, перенесено в мінімальний клас без wx; перевірено довжину та FNV-1a32 (1770 / c5fab3f2, 1836 / 0640dfae). Mock для пристрою й callback worker, не реальна аудіосистема. Ті самі 12 сценаріїв: попередній код **9 PASS, 3 FAIL**, виправлений **12 PASS, 0 FAIL**. Відтворено: pause_requested після pin не блокував queued begin; Pause перед pin callback не блокував створення media request; явний Play не скидав попередній intent до admission. Перші вісім перевірок застарілого owner та рівно один Play лишилися позитивними.
Команди: RES15_PLAY_MODULE=live_play_before python -m pytest -q test_deferred_play.py (exit 1); RES15_PLAY_MODULE=live_play_after python -m pytest -q test_deferred_play.py (exit 0). Локальні файли: /mnt/data/res15-reader-c4c53de/{live_play_before.py,live_play_after.py,test_deferred_play.py,before.txt,after.txt}. Два додаткові сценарії перенесено до існуючого lifecycle suite; повний пакет і нативний Windows ще не підтверджені. [PR #909](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/909), попередній source-only [run 46778807144](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46778807144) був IN_PROGRESS на dfad602, на момент звірення checkout і CPython PASS, регресійні тести ще не почалися.

## Попередні зрізи матриці (історичні SHA)
Дата звірення: 2026-12-01 UTC / 2026-12-02 local. Робочий HEAD: `cd79a68cb738df8bef50d9c039be424cb25c9f7f`.
Початкова передача: `dc811ba835e561d624f810a08d80a0cac96d7203`.
Поточний source+diagnostic SHA: `5000f6cad9390d4607f4ee2ee8bdb29f27b9ab6e` (topic projection 132 локальні PASS; повний CI NOT_RUN). Попередній кандидат source+test SHA: `ec154b3d3920dd61e3a6acd4d98b15e28c4ce704`, product tree `8aba5063082e7494aa741bf0225400ddac3b46ca` (повторний CI NOT_RUN; frozen predecessor CI окремо). Історичний receipt fix `ae4314ab07a2d189c44696264d79c99680bb5848` — 15 PASS. Попередній фактично перевірений source `2b620c25925670caa906abcef3497f0ae66ce757`, product tree `29da9d74f76b23fc8392b1b0fdeb026d6ddb2ce0`. Історичний source: `5580be9dbb109e3850e1b26705938471392c3f88` (cue preflight, native lock validation and prior integrated boundaries). Initial tested source: `c30df914a03d97a3c354f9f86eaf3565e65f3349`. Попередній PE/OCR/backup source: `12fe5f3c0a975e392fc3151da53824d01bc51b2e`. Попередній складений source SHA після чотирьох виправлень тестів: `47ea78549415e1d4cd4af35da38138aabfad33e4`; початковий складений source SHA: `0af2e85c9b4a8c79c9f543240169e29ec251e8c2` (окрема гілка RES-15, два батьківські коміти: свіжий робочий HEAD та #778). Попередній product source tree перевірено через повний Git tree `72d692a3ab7e7d6076b95c86100449ecea9bbc15` (історичне кореневе дерево). #251 `ecdeadb24d25ef7d42c1f2215d4950a466dd2afb` залишається окремим кандидатом. Історичні докази залишаються прив'язаними до власних SHA. Джерело вимог —
[авторське ТЗ](../OWNER_TECHNICAL_BRIEF_UK.txt), [передача](../CLOUD_HANDOFF_UK.md),
[актуальна специфікація](../UNIVERSAL_SCOPE_V3_FINALIZATION.md),
[приймання](../acceptance.md). Оновлювати цей файл, а не створювати конкуруючі матриці.
Статус усіх 18 напрямів для фінального релізу: OPEN; жоден локальний пробний тест,
PR чи історичний лог не переносить PASS на інший SHA. Докази PR нижче — звірені
метадані та описи виконаних тестів, не повторне виконання їхніх команд.





## Цикл 2026-12-01 UTC / 2026-12-02 local — SQLite projection, точна MP3 геометрія, CI

Робочий HEAD `cd79a68cb738df8bef50d9c039be424cb25c9f7f` підтверджено двічі. Попередній інтеграційний кандидат #864 `36f70229af5492a998b5ba102cf2c6eb605357dc` є нащадком робочого HEAD (301 ahead, 0 behind до цього циклу; compare обмежений 300 файлами, не повний tree audit). Окрема гілка `resonance/res15-topic-projection-36f7022`. Перевірено статуси #99, #152, #173, #199–202, #251, #847, #848, #845, #856, #861, #866, #867. Кореневий AGENTS і WORK_STATUS отримано; сім обов'язкових документів отримані, частина довгих відповідей обрізана, тому повне повторне читання не заявляємо. #99 merged; історичний dev2 #152 не накладати. #848 CI-only, не merge. #861 точний preimage engine_settings.py; #866 має іншу preimage media_worker.py, потребує контекстного узгодження. Обидва не накладено, як і #867.

### Фактичні підсумки цільового CI

[46760483272](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46760483272), job 143047435283, frozen source `e9816ea0923ef005defc3227931eb3e72bbd2df6`, diagnostic `4dfd57955739ba9f3e73a48f8332be635c126dd3`. Прямий журнал: 14 наборів, 13 успішних, 1 неуспішний, exit 1. 1077 PASS, 5 FAIL, 0 SKIP; підсумки по тестових файлах:

| Файл | PASS | FAIL |
|---|---:|---:|
| tests/extract/test_runtime_identity.py | 14 | 0 |
| tests/ui/test_desktop_query_jobs.py | 15 | 0 |
| tests/extract/test_res10_region_inventory.py | 877 | 0 |
| tests/audio/test_res12_written_snapshot.py | 40 | 0 |
| tests/storage/test_res12_pending_written_bytes.py | 22 | 0 |
| tests/audio/test_res03_export_receipt_identity.py | 15 | 0 |
| tests/storage/test_res12_sidecar_publication_digest.py | 10 | 0 |
| tests/storage/test_res12_catalog_publication_digest.py | 15 | 5 |
| tests/e2e/test_academic_workflow.py | 6 | 0 |
| tests/e2e/test_academic_workflows.py | 4 | 0 |
| tests/storage/test_backup_pending_integration.py | 16 | 0 |
| tests/e2e/test_audio_cli.py | 6 | 0 |
| tests/e2e/test_research_workflows.py | 5 | 0 |
| tests/audio/test_production.py | 32 | 0 |

DONE для вузьких OCR fingerprint, saved query, region inventory та MP3 receipt контрактів на frozen source; обидва синтетичні E2E маршрути (15 + 38 = 53 PASS). Не переносити на новий SHA. Артефакт 15546699072, SHA256 із CI `219aaea5393c1f75855f2ad8caefe025dcf93a8af477c326284635f0e5545d8e`.

П'ять FAIL restore fault-injection: database-flip, database-truncate (SQLite DatabaseError у pending_backup.py:252–253), original-flip/truncate/append (pending_backup.py:1324 ValueError про конфлікт оригіналу, але тест очікує staged payload). Усі п'ять — відмови, а не підтверджений допуск пошкодженого файлу. Старий тест ін'єктує збій одразу після _verify_contents, до pending typed validation. Пізніший #847 4af6d54 змінив тест на _sync_file(INCOMPLETE), після typed validation і перед публікацією. Новий test blob у #864 `62362ff1ca2ac2d2661ee6b0ad45644601cea39c`, production library_backup.py `1556fbee69550a7d6b6eaf5a2cefe17f05827f30`, тотожний #847 branch. Не послаблювати захист і не підміняти стару помилку PASS; рання відмова й нормалізація типу помилки окремі контракти.

[RES12 46760576541](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46760576541), source `4af6d54f34f4646a248517baec132c3050277ec1`: actual Windows targeted job 143047756479 — 245 PASS/0 FAIL, 279.04s; Linux targeted 143047757026 — 245 PASS/0 FAIL, 63.01s; Linux storage 143047757050 — 1486 PASS/0 FAIL, 70.01s. Windows storage 143047757000 CANCELLED, log 404. Ці 1976 виконань перекриваються, не є 1976 унікальними сценаріями. Команда targeted: `python -m pytest -ra -q tests/storage/test_res12_pending_written_bytes.py tests/storage/test_res12_catalog_publication_digest.py tests/storage/test_res12_sidecar_publication_digest.py tests/storage/test_pending_backup.py tests/storage/test_backup_pending_integration.py tests/storage/test_res12_real_complete_graph.py tests/storage/test_backup_reading_state.py tests/storage/test_backup_unified_audio.py tests/storage/test_transcription_backup.py`. Це донорське точне приймання, не повний Windows/NVDA і не PASS нового кандидата.

### DONE: #856 read-side TopicTree, контекстна інтеграція (напрями 11/13)

Не замінювати цілий donor topic_tree.py: він не містить Unicode surrogate guard уже інтегрованого #300. Збережено точний prefix приймального файлу `fe0f18bb481f3eadcc9981fedf6545429d2c176c`, перенесено лише `TopicTree.list_topics` з #856 `a8ba1db29b50d8f0500c27141a7525b9afe72e6b`. Виправлений blob `102aee14899423a65ef932cb76a1372b48190b9d` підтверджений GitHub і git hash-object. SQL projection обмежує передачу великих некоректних TEXT/BLOB; не обіцяє повну межу пам'яті SQLite. Збережено транзакцію, workspace isolation, root NULL, архівне дерево, _id/_name Unicode guards. Donor test blob `023ea1c5f34fd2444dddd9ba55faf712474e8498`, додаткові 90 незалежних сценаріїв `bca73cc8958119ac449fb6b48a9423a793b42019`. Ідентичний test SQL `3799fc4425bb5867e89e22e7ec192fe48032f083` і старі тести `0244c46e53b4010236de95ada18edd2e4e27c54c`. Реальний SQLite 3.46.1/Python 3.13.5 на локальних синтетичних БД UTF-8/UTF-16LE/UTF-16BE, українські, CJK, emoji, максимальні ID/name, oversized rows, invalid numeric/archive, сурогати, ізоляція. 90 нових: before 57 FAIL/33 PASS; after 90 PASS. Всі 132 (90 new + 34 donor + 8 old): before 91 FAIL/41 PASS, exit 1; after 132 PASS/0 FAIL, exit 0. Не сумувати повтори. Локальний повний модуль і точна SQL fixture, не весь застосунок. Джерельний коміт `329fa1676b5a34f9e43f987e0bb80d2c05cd81f7`. Команда з product root: `PYTHONPATH=src python -m pytest -q tests/reader/test_topic_tree.py tests/reader/test_res11_topic_tree_read_admission.py tests/reader/test_res15_topic_projection.py`. Локальна команда: `cd /mnt/data/res15-topic-convergence && PYTHONPATH=src python -m pytest -q -p no:cacheprovider --tb=no tests`. combined-after.log SHA256 `998d22a4296e223d578b9001b04bf15a034c5eaed86d253751a3987d2cd1e109`. Full desktop, production catalog migration, native NVDA NOT_RUN.

### MP3: окремий нативний доказ та експериментальна альтернатива (напрями 3/4/8)

Наявні локальні FFmpeg/FFprobe 7.1.5, LAME CLI 3.100 SHA256 `09b4b5c27915c767d9ad6591671e0d54705970ea694cfc4de0cb4df4c2133829`. Не додано runtime dependency, не змінено пін FFmpeg, не інсталював пакет. 216 комбінацій = 6 sample rates 8/16/22.05/24/44.1/48 kHz, mono/stereo, 18 коротких довжин 2304+offset; однаковий бітрейт для порівняння 64/128 kbps. Незмінний синтетичний PCM. Декодер FFmpeg і вимір WAV кадрів в усіх трьох режимах. 648 виходів:

| Режим | Точний PCM extent | Невідповідність |
|---|---:|---:|
| FFmpeg/libmp3lame | 124 | 92 |
| LAME CLI -T (без remux) | 216 | 0 |
| LAME CLI + FFmpeg -c:a copy, chapter | 124 | 92 |

FFmpeg remux відтворює ту саму групу +1…46 кадрів, хоча LAME output без remux точний. 648/648 вихідних WAV незмінні; заявлена кількість глав і sample format збережені. Це ізолює проблему до тракту формування MP3 gapless metadata/muxing, не доводить конкретну upstream функцію. Підтверджує окрему перспективу: зберігати оригінальний LAME Info/Xing і весь MPEG payload при додаванні глав.

Друга незалежна конфігурація: взято лише синтетичний ID3v2.3 prefix з FFmpeg remux, додано до незмінного LAME MPEG payload, без редагування delay/padding або підрізання/доповнення PCM. 216/216 exact decoded frames, 432/432 глави з точними українською/англійською назвами, максимум відхилення межі 0.5 ms (формат ID3 — мілісекунди), 216/216 byte-identical MPEG payload, 216/216 unchanged WAV. 864 незалежні виходи у чотирьох режимах: 680 exact / 184 mismatch. Не плутати з тестами програмного адаптера або перцептивною якістю MP3 (lossy).

Скрипти `scripts/res15_mp3_probe/qualify_lame.py` blob `78200dd0a1ff08fb6fe07ebd5ac0dbae549be6c2` і `scripts/res15_mp3_probe/preserve_mpeg_chapters.py` blob `bd8480f123cd437b6e87db5a705a9948b19172ba` exact readback. Команди: `python scripts/res15_mp3_probe/qualify_lame.py --output results.json --workers 4` (exit 1 як очікуваний діагностичний FAIL) і `python scripts/res15_mp3_probe/preserve_mpeg_chapters.py --output chapter-results.json --workers 4` (exit 0). Локальні докази `/mnt/data/res15-lame-diagnostic/`, results.json SHA256 `4c2dee26e014ebe3619c4061ededc5a2806ab143e10e107f2d9b82b51f2cda4b`, chapter-results.json SHA256 `75386af64da38e83f30e07ec0e3ba848f81ff987f7f702c1aad78a073ac263e9`. Це diagnostic-only, не переносити експериментальний parser у продукт без bounded streaming, validated ID3/metadata/seek, rights, pinned Windows LAME, independent decoder, multi-hour tests, CBR/VBR, other bitrates and full receipt publication. Windows FFmpeg 9.1 +529 frames FAIL не закрито.

Source+diagnostic head `5000f6cad9390d4607f4ee2ee8bdb29f27b9ab6e`: compare до #864 7 ahead/0 behind, рівно п'ять файлів, один production modified, чотири additions. Новий повний CI та обидва E2E на цьому head NOT_RUN; синтетичні E2E вище належать frozen e9816ea. Усі 18 напрямів, 8 окремих мовних можливостей, real voice inference/listening, NVDA, signature and rollback: фінальні gates OPEN. Не merge main/carr-library, не компілювати та не інсталювати фінальний застосунок.

## Цикл 2026-12-01 — OCR, збережений пошук, backup convergence та ізоляція MP3

Базовий робочий HEAD `cd79a68cb738df8bef50d9c039be424cb25c9f7f`. Окремий кандидат `ec154b3d3920dd61e3a6acd4d98b15e28c4ce704`, product tree `8aba5063082e7494aa741bf0225400ddac3b46ca`. Сім стартових документів отримані; повний повторний детальний огляд не завершено. WORK_STATUS_UK прочитано. #99 merged; #152/#173/#199–202 відкриті. Прямий Git DNS exit 128; API працює. Не встановлював і не компілював фінальну програму.

- **DONE (receipt contract, historical exact SHA only):** [CI 46754802644](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46754802644) SUCCESS, job 143027345348, diagnostic `580237e883d40066247f9bb0c4d76e5c6b6a0895`, source `ae4314ab07a2d189c44696264d79c99680bb5848`. `python scripts/ci_check.py --jobs 2 tests/audio/test_res03_export_receipt_identity.py`: 15 PASS, 0 FAIL, 0 SKIP, exit 0. Справжній MP3 receipt та чотири негативні перевірки пройшли; нативна gapless точність залишається окремим FAIL.
- **IN_PROGRESS (OCR fingerprint):** історичні 12 FAIL у `tests/extract/test_runtime_identity.py` локалізовано до застарілого duck-typed Settings проти фактичного Config (page_ocr.py:133). Коміт `0ed9bebb09a3d219e7f74d6a9dc8240b7c048561`: справжній Config, фактична межа discovery/run_ocr, контроль хешів, негативний сценарій SimpleNamespace. Виробничу валідацію не послаблено.
- **IN_PROGRESS (saved query):** історичні 4 FAIL у `tests/ui/test_desktop_query_jobs.py`: AST-завантажувач без __name__/__package__, застарілі атрибути моделі діалогу/фрейма. Коміт `132d9261250097ccd2b86f77ad7fc633017ee9b3`: пакетний контекст і реальний контракт scope/working; додано 8 сценаріїв (5 невалідних індексів, late cancellation, duplicate completion, replaced library). Виробничий код не змінено.
- **DONE (OCR paragraphs, isolated exact-source regression):** #849 exact donor `99e833db38c11a0cace36aa6262ddf24ec234233`, попередній blob `550a45e8e1ef50a5f2604452b07b03ea01fbe543` ідентичний. `ocr_regions.py` blob `981e70e2c162a43fa1726177463b8eb8506ffa51`, регресія `test_res10_region_inventory.py` blob `9de6a8201c0ba8d81e961139fbbc0ee09c9cb8da`; усі раніше прийняті абзаци зберігають пізні рядки після досягнення ліміту. Незалежно повторено локально: baseline exact blob 660 FAIL / 217 PASS, exit 1; integrated exact blob 877 PASS, 0 FAIL, 0 SKIP, exit 0. Обидві копії та тест звірені git hash-object. OCR engine та detector підмінені лише у тестовій fixture; це перевірка інвентарю/геометрії, не точності розпізнавання. Команди: `RES10_REGION_SOURCE="$PWD/ocr_regions_before.py" python -m pytest -q --tb=no -p no:cacheprovider test_res10_region_inventory.py` та `RES10_REGION_SOURCE="$PWD/ocr_regions.py" python -m pytest -q --tb=short -p no:cacheprovider test_res10_region_inventory.py`. Локальний каталог `/mnt/data/res15-ocr-region-regression/`, before.txt SHA256 `95f401c06c6b358441ad2828added09c805804722d7ecf55e9790778c5418b57`, after.txt SHA256 `3ba3c616d053fd15ebd6a2950eb249771a20b61994ea75d1fbcd101f0c7cc8f7`. PR #864 підтверджено GitHub. П'ять OCR blobs #831 вже тотожні, повторно не накладалися.
- **DONE (tree reconciliation only):** frozen #847 `c97be97b856a76d19cd094d067a762a0bb821c38` успадковує #841/#843/#838. Під час роботи #847 просунувся до `4af6d54f34f4646a248517baec132c3050277ec1`. Повні три дерева без truncation; чотири шляхи OCR/UI та чотири нові backup paths неперетинні. Двобатьківський коміт `ec154b3d3920dd61e3a6acd4d98b15e28c4ce704` зберігає exact blobs; перевірено все дерево 2160 entries, 0 неочікуваних змін. Це структурна перевірка, не інтеграційний тест відновлення.

### Історичний повний CI

[46749455555](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749455555), source `c30df914a03d97a3c354f9f86eaf3565e65f3349`, diagnostic `38e332ae02ee9993663097cb1e2181aaa17f6202`. Сім завершених shard logs та доступні підсумкові рядки двох скасованих shard logs: 680/1042 файлів, 23883 PASS, 175 FAIL/ERROR, 22 SKIP; 362 файли без підтверджених підсумків. Не є результатом поточного SHA.

| Shard | PASS | FAIL | SKIP | Files |
|---|---:|---:|---:|---:|
| 9 | 3714 | 7 | 3 | 87 |
| 11 | 2258 | 10 | 10 | 86 |
| 6 (partial, cancelled) | 1990 | 5 | 0 | 50 |
| 8 (partial, cancelled) | 536 | 0 | 0 | 22 |

Додаткові групи FAIL: chunk cache budget (1), retained assets (1), native launcher (3), common backup (1), evidence draft (1), transcription tool (3), provider transport (2), source wheel (4), backup content revalidation (1), typed local tools (1), import sidecar snapshot (4). Shard 5 не має підсумків; логи shard 1/10 недоступні (404). Не прирівнювати скасування до PASS.

### MP3: реальна незалежна діагностика Linux

FFmpeg 7.1.5-0+deb13u1, ffmpeg SHA256 `e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a`. 432 синтетичні варіанти: 6 частот, mono/stereo, 18 довжин 2304+offset, з главою/без. Прямий CLI, не адаптер. 248 точних довжин, 184 FAIL (+1…46 кадрів), 432/432 незмінних WAV і правильна кількість глав. Для всіх 432 довжина, обчислена з Xing/Info encoder delay/padding, та сума packet duration мінус skip/discard дорівнюють фактично декодованій довжині. Наприклад 8 kHz mono 2305 PCM frames -> 2351, tag frames=7, coded=4032, delay=576, padding=1105, skip=1105, discard=576. Це додатковий доказ проблеми на рівні записаної gapless геометрії, не доказ конкретного виправлення upstream. Windows 9.1 +529 frames FAIL не закрито.
Команда: `python probe_mp3_packet_geometry.py --output packet-geometry.json --workers 4`, exit 1 навмисно при mismatch. Локальні файли `/mnt/data/res15-codec-isolation/probe_mp3_packet_geometry.py` SHA256 `e100f9a768f092f2c20ca6cca5039b6736277aa04ffd0bd3ce388e7ff59ccb76`, `packet-geometry.json` SHA256 `70bf6f3edc59c587007c10346ecb7986dd80aef9b7782fcfbdbf3be6738deb4e`.

### Новий цільовий CI

[46760483272](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46760483272), diagnostic `4dfd57955739ba9f3e73a48f8332be635c126dd3`, frozen source `e9816ea0923ef005defc3227931eb3e72bbd2df6`, product tree `4089473068fb279d214287547fabe1a8302e404f`. 14 файлів, включно з OCR fingerprint, region cap, saved query, receipt, written snapshot, catalog/pending/sidecar publication, двома синтетичними маршрутами. На момент останнього звірення checkout/setup Python PASS, provision IN_PROGRESS, виконання тестів NOT_RUN. Локальний isolated region regression 877 PASS підтверджено окремо. Наступний двобатьківський кандидат потребує окремої регресії; жодний результат не перенесено автоматично. #840 AAC адаптація, #835 atomic guard — необхідне узгодження контекстів, не накладені. 18 напрямів OPEN; професійний клон, мовні профілі, слухова оцінка, нативні клавіатура/NVDA, підпис і відкат NOT_RUN (немає відповідного підтвердженого середовища й доказів).

## Цикл 2026-12-01 — аудит часткового повного CI та узгодження тестових контрактів

Робочий HEAD `cd79a68cb738df8bef50d9c039be424cb25c9f7f` (повторно звірено compare, identical), інтеграційний parent #837 `e2eebd22615c6a89b1ddf8a31b15a39e3df354e0` (нащадок актуального #828 `2baec13e4a822dabde50d2efd626708abbdabe72`). Новий source `2b620c25925670caa906abcef3497f0ae66ce757`. Змінено тільки два тестові файли, без послаблення виробничих перевірок. #99 merged; #152/#173/#199–202 open. Сім стартових документів отримані, повний повторний детальний перегляд не завершено. Реєстр WORK_STATUS_UK прочитано. Прямий Git DNS exit 128; GitHub API працює.

### Частковий фактичний результат [46749455555](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749455555)

Діагностичний SHA `38e332ae02ee9993663097cb1e2181aaa17f6202`, source `c30df914a03d97a3c354f9f86eaf3565e65f3349`. Підрахунок із рядків junit_passed/failed/skipped/pytest_exit у п'яти завершених job logs, а не перенесення PASS на новий SHA. 435/1042 файлів, 15385 PASS, 153 FAIL/ERROR, 9 SKIP. 6 jobs виконуються, 1 queued. Решта 607 файлів ще не має перевіреного підсумку.

| Shard / job | PASS | FAIL/ERROR | SKIP | Files |
|---|---:|---:|---:|---:|
| 0 / 143008219053 | 2712 | 54 | 3 | 87 |
| 2 / 143008219265 | 2573 | 16 | 2 | 87 |
| 3 / 143008218419 | 3932 | 20 | 1 | 87 |
| 4 / 143008219092 | 3873 | 22 | 3 | 87 |
| 7 / 143008219042 | 2295 | 41 | 0 | 87 |

Пріоритетні групи: 29 native Windows vault failures на Linux (не доказ дефекту Windows vault); 45 standard installer failures (invalid installation target / native package identity), 5 uv wheelhouse failures (trusted executable missing), 9 KX-47 symlink fixture failures, 3 retained-source search cancellation spy failures, 12 OCR identity fixture type errors, 9 spelling optional-component failures. Інші помилки не класифікуються автоматично як fixture-only. Cue admission 2 failures already covered by #828 corrected 473 PASS on Linux/Windows; #837 already contains updated backup crash fixture and recovery boundaries. Усі історичні FAIL зберігаються; підтвердити повторним тестуванням актуального source.

### Патчі тестів

- `tests/e2e/test_retained_source_search_integrity.py`: три spies передають обов'язковий keyword `cancelled` та інші аргументи оригінальному resolve. Додано перевірку callable. Не змінено asserts cache, selection retention, deadline, authorization, exact quote. Коміт `1ba9b106e2f6ef9d551f5563039f6f83b608d99f`. Повторне виконання NOT_RUN на момент публікації.
- `tests/audio/test_kx47_voice_profile.py`: у synthetic peer tests обрано canonical existing Python executable через Path.resolve(strict=True); production rejection of linked runtime assets unchanged. Коміт `2b620c25925670caa906abcef3497f0ae66ce757`. Повторне виконання NOT_RUN на момент публікації.
- Підтверджено focused historical CI [46749208235](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749208235): Linux 1922 PASS, 2 SKIP; Windows 154 PASS, 2 SKIP (strict FAIL); 15 academic and 38 production/CLI routes PASS on c30df91, not new source. Exact pinned MP3 144/432 PASS, 288 FAIL remains OPEN. Earlier #828 correction and native isolation preserved below.

Усі 18 напрямів OPEN. Нова мовна кваліфікація, реальний професійний клон, слухова оцінка, інтерактивне Windows/NVDA, цифровий підпис/відкат NOT_RUN. Немає фінального build/install/merge. Наступні незалежні дії: exact-source fixture CI; platform-aware remaining full suite with explicit mandatory Windows/optional components; review separately pinned MP3 runtime correction without altering source PCM.


### Фактичні результати та продовження цього циклу

**DONE — #838**, нащадок #837, робоча гілка `resonance/res15-shard-contracts-e2eebd2`. Повне порівняння нетрункованих дерев parent e2eebd2 та e3946955: 2069 записів в обох, 2066 незмінних, два тестові файли й єдина матриця змінені, нуль вилучень і сторонніх змін. #837 успадковує #828 (ahead 3, behind 0); не створено дубліката recovery. #822 вже наявний: ordered token equality в `_matching_ocr_blocks`, test blob e4d1825ff04db16153ca9c1f62022b8d48dd2b8e ідентичний donor b31d22d.

**CI [46753649437](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46753649437) SUCCESS**, diagnostic b19f9cbd123507c30856d58ee042dfb71b8747fd, parent 2b620c25925670caa906abcef3497f0ae66ce757, product tree 29da9d74f76b23fc8392b1b0fdeb026d6ddb2ce0. 5/5 strict suites, 39 PASS, 0 FAIL, 0 SKIP: KX47 13, retained source 11, academic 6+4, research 5. Попередні 9+3 failures не відтворюються після двох fixture patches. Synthetic toolkit child, file/WAV contracts, not actual professional clone. [Artifact 15545350136](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46753649437/artifacts/15545350136), GitHub-reported digest sha256:dd50f2bebbf2e3ed8d4a424f78b15f241433618289cde6340c0da1c5707b79de.

**CI [46754162438](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46754162438) FAILURE**, diagnostic 39a8889908da5288f3a576c9afe60b88d713d85a, identical product parent 2b620c2 asserted. 11 suites, 10 strict PASS, 1 strict FAIL. 610 PASS, 1 FAIL, 0 SKIP: OCR boundaries 387; audio CLI 6; export receipt 10 PASS / 1 FAIL; production 32; job integrity 26; backup metadata 4; project backup 28; pending integration 16; crash backup 5; library backup 42; reading-state backup 54. Both synthetic application routes (15 document/academic/research + 38 production/CLI) now PASS on 2b620c2. The seven recovery files yield 175 PASS. Neither route proves NVDA, actual cloning or language quality. [Artifact 15544821686](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46754162438/artifacts/15544821686), GitHub-reported digest sha256:96701e4c268a0c80d8d3cdb70b7ba8531c1aa0ca5e545828140912959a57aeb9. Combined two nonoverlapping runs: 649 PASS, 1 FAIL, 0 SKIP, 16 files.

**MP3 book receipt failure reproduced and localized**: `tests/audio/test_res03_export_receipt_identity.py::test_source_reuse_and_saved_completion[2-mp3]`, `book_export.py:62`, `production._verified_output` requires `measurement_artifact`, `encoded_measurements`, `encoded_peak_guard`; old fixture wrote placeholder bytes and omitted these fields. Commit ae4314ab07a2d189c44696264d79c99680bb5848 uses actual `encode_peak_guard` on synthetic WAV to produce MP3 and exact receipt, adds four independent negative cases (missing measurement, wrong hash, missing guard, wrong decision). Production verification untouched. [Targeted CI 46754802644](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46754802644), diagnostic 580237e883d40066247f9bb0c4d76e5c6b6a0895, NOT_RUN final results at this record, no claim of fix verified. Separate from pinned FFmpeg 9.1 +529 decoded frame defect, which remains FAIL (288/432 cases).

Commands (carr-library): `python scripts/ci_check.py --jobs 2 tests/e2e/test_retained_source_search_integrity.py tests/audio/test_kx47_voice_profile.py tests/e2e/test_academic_workflow.py tests/e2e/test_academic_workflows.py tests/e2e/test_research_workflows.py`; `python scripts/ci_check.py --jobs 3 tests/audio/test_production.py tests/e2e/test_audio_cli.py tests/test_res10_ocr_word_boundaries.py tests/audio/test_res03_export_receipt_identity.py`; `python scripts/ci_check.py --jobs 3 tests/audio/test_res12_backup_metadata_admission.py tests/audio/test_project_backup.py tests/audio/test_job_integrity.py tests/storage/test_library_backup.py tests/storage/test_library_backup_reading_state.py tests/storage/test_backup_pending_integration.py tests/storage/test_crash_backup.py`; targeted rerun `python scripts/ci_check.py --jobs 2 tests/audio/test_res03_export_receipt_identity.py`. No local complete source checkout; logs in GitHub Actions. All 18 release gates remain OPEN.


## Цикл 2026-12-01 — межі скасування, literal Markdown, cue lock, citation timeout і реальна кваліфікація FFmpeg 9.1

Робоча база на початку `cd79a68cb738df8bef50d9c039be424cb25c9f7f`, parent #803 `4affdd72e3f4f413a14128943a59f4d3416a1643` (261 ahead/0 behind робочої бази), source `c30df914a03d97a3c354f9f86eaf3565e65f3349`, root tree `6bf7ed1e94ba2149de4491bad02b99a558f1026b`, product tree `0e726cd2e8815c67762ea84941018f9153c40e14`. Нетрунковані дерева: 2047 leaf entries, 15 змінених paths щодо parent (8 additions, 7 modifications, no deletions or out-of-product changes). #99 merged; #152/#173/#199–202 open; #805 supersedes overlapping #792/#799. Усі сім обов'язкових документів отримані, повне повторне читання не завершено. Прямий git ls-remote DNS exit 128; GitHub API read/write works.

| Unit / direction | Exact implementation | Acceptance |
|---|---|---|
| RES-06 (6,15) | #798 cancellation mapping in assistant/service.py at audio.produce; RenderCancelled becomes InterruptedError, preserving checkpoint; exact donor stop-contract tests. Commit 27f1669d73185220fa572cf28eec9ff500b2df22 | Source composed, real Flite cancellation/restart CI pending. |
| RES-09 (9,18) | #789 inline literal emitter + translation_literals.py and exact donor tests, preserve stronger integrated cross-page fencing/heading/MAX_SECTIONS. Same commit. | Source composed, no real translation/language quality claim. |
| RES-05 (4,5,15) | #805 native nontruncating cue lock, same-family exclusion, sound wrapper and positive rounded-duration admission; preserve existing binary checks, durable receipts, MusicGen revision and old FFmpeg filter compatibility. Commit 70d1e57c9ea815039dc9c26b45953382f01e1e21. | Windows 154 PASS, 2 host-specific SKIP; strict suite not green. |
| RES-10 (10–13) | Partial #796: pdf_review_attestation.py, printed_label_attestation.py, text_attestation.py propagate InterruptedError and TimeoutError rather than swallowing under OSError. Exact donor test adds nine scenarios; all four blobs identical to donor. Commit c30df914a03d97a3c354f9f86eaf3565e65f3349. Nine other donor paths already identical; five divergent paths require reconciliation. | Source composed, regression CI pending. |
| RES-15 (3,4,8) | Existing probe_mp3_gapless.py on exact pinned Windows FFmpeg 9.1, no production workaround. | **FAIL** 288/432 cases; 144 PASS. |
| RES-15 (all) | Exact complete inventory CI 1042 tracked pytest files (1036 tests, 3 bootstrap, 3 contract probes), 12 disjoint shards, strict existing loopback allow list, no final build/install. | IN_PROGRESS, no total PASS claim. |

Focused diagnostic [46749208235](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749208235), commit 1d103f40bea19e886fdea0b480f9ee615a88ca15, diagnostic adds workflow only; identical product tree asserted. Windows job 143007321108 completed FAILURE: 34 cue family PASS + 100 sample duration PASS + 20 nondestructive PASS, 2 SKIP (host disallows replacement of open lock), zero pytest failures. Strict ci_check correctly rejects required skips. Native runtime admission (archive hash/size, binary hashes and --verify-native) SUCCESS. Windows Server 2025, Python 3.11.9, FFmpeg and ffprobe 9.1-full_build-www.gyan.dev. Source lock SHA256 34992db6bd04f54e83a1ee3faa03c906b419f2c2289f8a86826106a71e163a86; FFmpeg SHA256 3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf; ffprobe SHA256 ff181a5b52664aae7a9f673c3a718440706b33511e8a3e38064ff4f21f1a7bed; adapter SHA256 b9ade72629266a256abdf6acf2bd8708e0b5511aba5765fe5f93a31048e5bb78. Downloaded [artifact 15540683276](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749208235/artifacts/15540683276), SHA256 efcdf0c7f68c6b57f806de03078fbf85f9f0f47c53e4a7b9fb1e4bfea296c7ad; parsed all 432 JSON records locally. Exact source unchanged 432/432; chapter checks 432/432 (216 with actual chapters); maximum chapter boundary error 0.5 ms; zero execution errors.

| Rate Hz | PASS | FAIL | Decoded frame delta |
|---|---:|---:|---:|
| 8000 | 0 | 72 | +529 |
| 16000 | 0 | 72 | +529 |
| 22050 | 0 | 72 | +529 |
| 24000 | 0 | 72 | +529 |
| 44100 | 72 | 0 | 0 |
| 48000 | 72 | 0 | 0 |

All mono/stereo and with/without chapter combinations at the four lower rates reproduce the same +529 frames. This is not a missing dependency or chapter error; root cause within encoding/muxing/decoding remains to isolate. Historical Linux 7.1.5 288/432 PASS, 144 FAIL remains separate. No canonical WAV alteration, no tolerance relaxation, no claim of MP3 readiness. 96000 excluded by probe due mandatory resampling. Commands (from carr-library, pinned binaries on PATH): `python scripts/ci_check.py --jobs 2 tests/audio/test_res05_cue_family_ownership.py tests/audio/test_res05_sample_duration.py tests/audio/test_res05_cue_lock_nondestructive.py`; `python scripts/probe_mp3_gapless.py --ffmpeg $env:CARR_FFMPEG --ffprobe $env:RES15_FFPROBE --source-lock packaging/audio-runtime/source-lock.json --report res15-windows-boundaries/mp3-gapless.json --workers 2` (exit 1). Linux job 143007321655 IN_PROGRESS (25 planned files incl both synthetic routes; no results counted yet).
Full-source [46749455555](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749455555), diagnostic commit 38e332ae02ee9993663097cb1e2181aaa17f6202; same product source identity asserted. 12 shards; max 6 parallel, fail-fast false; exact tracked inventory verified against Git tree, sorted shard selection, `python scripts/ci_check.py --jobs 3` plus `--allow-loopback` only for existing authorized suites. Tesseract eng/ukr/slk, LibreOffice/Pandoc provisioned for tests. IN_PROGRESS, no final aggregate yet.

All 18 release directions OPEN; unchanged historical evidence and criteria below. New language qualification, actual cloning/listening, physical/natively controlled keyboard/NVDA, digital signature and rollback NOT_RUN (no suitable licensed model/acoustic/interactive release setup in this run). No final compilation, installation or canonical branch merge. Next: isolate +529 at low-rate MP3 without changing PCM timeline; resolve strict native lock skip and outstanding five #796 paths; collect full shard receipts and rerun affected integration paths before release.


### Завершені докази та додатковий патч цього циклу

**DONE — focused Linux 46749208235:** 25/25 files executed; 24 strict PASS, one strict FAIL due only to two Windows-specific binary guard skips. 1922 PASS, 0 pytest FAIL/ERROR, 2 SKIP. Assistant/translation group 165 PASS (8 render-stop, 68 fence, 30 literal, 20 Markdown, 19 retained-page, 17 structure, 3 backup). Music group 253 PASS + 2 native-Windows SKIP. Citation + routes 1504 PASS (1403 cancellation, 13 PDF, 15 printed, 20 text, 53 routes). Both synthetic routes 15 academic and 38 production/CLI PASS; real Flite/FFmpeg exercises, not professional clone listening. [Artifact 15540809101](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46749208235/artifacts/15540809101), SHA256 ffd72ae3b1dc37a65f0c2917b6c2b0993a2050d24e2097bf874f3166b2f4386b. First focused Windows 154 PASS, 2 SKIP and MP3 144 PASS, 288 FAIL remain truthful receipts for c30df91.

**DONE — direct pinned MP3 isolation [46750365966](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46750365966), diagnostic commit 090f005363097f3b8847f64773734bf8f3f75b29:** 96 real encodes, 192 actual decodes; 64 encode configurations at four lower rates produce +529 frames under both native decoders mp3 and mp3float, 32 at 44.1/48 kHz exact. This is diagnostic success, not 96/96 gapless PASS. 24/24 adapter vs direct 192k files byte-identical; direct 64k and VBR q2 reproduce the same offset. All 96 source files unchanged, zero exceptions. Low-rate first packet reports skip_samples=576; high-rate 1105. Example 8k/2304 input, 6 x 576 coded samples, first skip 576 and last discard 47 => 2833 decoded samples (+529). Source-level explanation consistent with the exact source pin: [audio_frame_queue.c:123–137](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/libavcodec/audio_frame_queue.c#L123-L137) spreads output_delay over packets (first 576 and remaining 529), [mp3enc.c:389–399](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/libavformat/mp3enc.c#L389-L399) sums trailing padding but uses first nonzero priming minus 529; [mp3dec.c:265–270](https://github.com/FFmpeg/FFmpeg/blob/74e4393595cf2b5857f0da925c4e0dd74ea306e5/libavformat/mp3dec.c#L265-L270) reconstructs it. Strongly localized to upstream muxer initial priming aggregation, not product adapter or bitrate. Candidate upstream correction must sum the initial contiguous skip samples before subtracting decoder delay once, and must be qualified on a separately reviewed runtime; no upstream modification, new build or admission change made here. Keep 288 failed cases OPEN; no heuristic trim, no silent resampling, no release green. [Artifact 15540334424](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46750365966/artifacts/15540334424) SHA256 0d8413ccc0befec479f15bd182c142301b498327c006271b13fa6301e5d93af0.

**DONE — reproduced and fixed actual cross-module cue preflight regression.** Full shard 2 reproduced two failures in tests/audio/test_res05_cue_admission.py: pre-cancelled or insufficient-space sound requests left an otherwise unused cue lock (expected no artifacts before admission). No unsafe lock deletion. Product music.py extracts common exact sound frame geometry and capacity check, validates cancellation and capacity before acquiring/creating the lock, rechecks both under lock; if space changes after admission, no worker/output/receipt, stable empty lock released. Commit 99601139e749993a3ad22c61c5f63f0fa76e031b plus new disk-race regression commit 5580be9dbb109e3850e1b26705938471392c3f88. Native lock test no longer skips when OS blocks unlink of open lock: verifies retained identity/empty bytes and actual release/reuse, while POSIX replacement case still protects foreign nonempty payload and rejects reuse. Test threshold not weakened. Final changed source (including prior matrix metadata) `5580be9dbb109e3850e1b26705938471392c3f88`, root `6cc778857fb9e8f1e4f8d897424d184a51b0fda0`, product `c9273236f66e9fee776ffa8e6165cde55a71fa42`, 2047 leaves. [CI 46750976528](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46750976528), diagnostic 8a0291dcc0504aa42fd9a14ca6f16a278d6bb45f, identical product tree asserted: SUCCESS both hosts, 473 executions PASS, 0 FAIL/ERROR/SKIP. Linux 290/290 in 11 suites (admission 11, family 34, lock 22, duration 100, shared lock 12, music 25, checkpoint 16, scratch 23, filter compat 7, production 32, render-stop 8). Windows 183/183 in five suites (admission 11, family 34, lock 22, duration 100, binary guard 16 including two actual Windows share-lease tests with admitted FFmpeg). Both previously failing sound cases PASS, new disk race PASS, both prior platform lock skips and two Windows guard gates executed without skips. Exact command `python scripts/ci_check.py --jobs 2 tests/audio/test_res05_cue_admission.py tests/audio/test_res05_cue_family_ownership.py tests/audio/test_res05_cue_lock_nondestructive.py tests/audio/test_res05_sample_duration.py` plus remaining host-specific suites listed in diagnostic workflow. [Linux artifact 15543345128](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46750976528/artifacts/15543345128) SHA256 34349f2089963f70fa2ce06d43103ccab6ca3a7e49d8aada2b0957318e5d092a; [Windows artifact 15542911936](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46750976528/artifacts/15542911936) SHA256 55e4fb2adcde5e78886214cb0d5bd9f5b49457786a717da1d97fe18e61ca88a0. Synthetic routes and pinned MP3 proof above remain tied to c30df91; do not claim new MP3 qualification for test-only/source changes not included there.

**Full source prior exact c30df91 partial checkpoint:** 5/12 completed shards (0,2,3,4,7), 435/1042 files; 15385 PASS, 153 FAIL/ERROR, 9 SKIP. Remaining shards active or queued, final aggregate not known. Known environment gates: native Windows vault/UI requirements, isolated installed-origin probes, optional spelling dependencies; actual defects/contract mismatches separately include preflight lock regression (fixed above), export receipt identity, recovery publication and assistant deadline. Do not equate 153 failing test cases with 153 product bugs. Do not rerun installer/build gates by compiling or installing the final product. Stacked [PR #828](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/828) is draft. New parallel #831 explicitly uses #828 as base; preserve donor work, no automatic merge. #827 recovery, #832 music, #834 book navigation remain distinct candidates; avoid duplicate changes.

## Цикл 2026-12-01 — завершений повторний CI, PE і локалізовані діалоги

Робочий HEAD перевірено: `cd79a68cb738df8bef50d9c039be424cb25c9f7f`. Поточний новий складений source: `12fe5f3c0a975e392fc3151da53824d01bc51b2e`, root tree `215706c6d8edb8c3ea64ada146e022bfe9c65473`, окрема гілка `resonance/res15-ui-pe-5f820aa`, parent #790 `5f820aac1697877d41f6e4f91519126ee2c906ed` (258 ahead, 0 behind робочої бази). Три донори складено цілими точними blobs: #791 `a84546a6ff0b61ae51e1bd928166af56dca0bc33`, #802 `c6e421a1ef69ab3d2ab0ce91b7582fcaaa348bd7`, #794 `8285dc61e4c682a6ff54d2e7d0063458283bf077`. Нетрунковані дерева Git: усі 2039 leaf entries точно збігаються з очікуваною композицією, 11 змін щодо parent (7 нових, 4 змінені), 0 видалень, 0 змін поза carr-library. Спільний studio_dialog_language.py `7b36b90dd7da4b5cae2bda8e794068ec53f5e066` ідентичний в обох донорах і parent, повторно не записаний. #99 merged; #152/#173/#199–202 open. #251 `ecdeadb24d25ef7d42c1f2215d4950a466dd2afb` separate conflicting candidate, not blindly merged. #798 assistant/service.py та #789 translation_structure.py відрізняються від прямої бази в інтегрованому дереві; #799/#792 змінюють спільний music.py. Не перезаписувати їх цілком. #796 також потребує окремої reconciliation.

**DONE — повторний CI попереднього source, не фінальне приймання:** [46728362037](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46728362037), job 142932542336, diagnostic `b69103343dcf1306637378a8eaeec66cba09debe`, exact tested product source `47ea78549415e1d4cd4af35da38138aabfad33e4`. All 34 planned suites executed; 33/34 suites PASS, 3418 junit PASS, 0 FAIL/ERROR, 1 SKIP. Nine previous fixture errors no longer reproduced. Eight previously NOT_RUN suites executed (151 PASS). Overall job FAILURE solely because Linux skips test_actual_installed_windows_sapi_voice and strict ci_check rejects required skips. Keep the native gate open; do not loosen ci_check. Source group 309 PASS + 1 skip; workers 151 PASS; document component 2905 PASS; routes 53 PASS. Subtests and previous duplicate runs not added. Exact [artifact 15533326660](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46728362037/artifacts/15533326660), SHA256 `8069bbb418e299d5aa435cce7f18bdcdfcd5395f16ccf9c8ccedbc839d62f24e`, 14 files, GitHub log receipts:

| Suite | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| tests/audio/test_kx47_omnivoice.py | 4 | 0 | 0 |
| tests/audio/test_engines.py | 26 | 0 | 1 |
| tests/audio/test_res01_managed_admission.py | 27 | 0 | 0 |
| tests/audio/test_res01_omnivoice_final_admission.py | 31 | 0 | 0 |
| tests/audio/test_voice_profiles.py | 26 | 0 | 0 |
| tests/audio/test_res01_voice_final_admission.py | 42 | 0 | 0 |
| tests/reader/test_res02_live_source_boundaries.py | 20 | 0 | 0 |
| tests/reader/test_res02_reader_lifecycle.py | 34 | 0 | 0 |
| tests/reader/test_live_speech.py | 50 | 0 | 0 |
| tests/ui/test_live_reading.py | 27 | 0 | 0 |
| tests/ui/test_managed_voice_profiles.py | 15 | 0 | 0 |
| tests/storage/test_live_reading_backup.py | 7 | 0 | 0 |
| tests/e2e/test_import_worker.py | 11 | 0 | 0 |
| tests/e2e/test_import_batches.py | 20 | 0 | 0 |
| tests/e2e/test_import_worker_publication.py | 34 | 0 | 0 |
| tests/e2e/test_import_scan_pages.py | 11 | 0 | 0 |
| tests/e2e/test_pdf_review_cancellation.py | 4 | 0 | 0 |
| tests/ingest/test_res10_v5_receipts.py | 17 | 0 | 0 |
| tests/e2e/test_extended_document_workflows.py | 36 | 0 | 0 |
| tests/ingest/test_res10_batch_crash_matrix.py | 18 | 0 | 0 |
| tests/test_res10_scan_control_signal.py | 80 | 0 | 0 |
| tests/test_res10_metadata_cancel.py | 217 | 0 | 0 |
| tests/catalog/test_res10_catalog_admission.py | 60 | 0 | 0 |
| tests/extract/test_ocr_preset_boundaries.py | 283 | 0 | 0 |
| tests/citations/test_res10_encrypted_pdf_review.py | 1056 | 0 | 0 |
| tests/extract/test_res10_runtime_control_signals.py | 104 | 0 | 0 |
| tests/reader/test_res02_fragment_admission.py | 18 | 0 | 0 |
| tests/catalog/test_res11_catalog_report_boundaries.py | 15 | 0 | 0 |
| tests/extract/test_res10_epub_control_signal.py | 1072 | 0 | 0 |
| tests/e2e/test_academic_workflow.py | 6 | 0 | 0 |
| tests/e2e/test_academic_workflows.py | 4 | 0 | 0 |
| tests/e2e/test_audio_cli.py | 6 | 0 | 0 |
| tests/e2e/test_research_workflows.py | 5 | 0 | 0 |
| tests/audio/test_production.py | 32 | 0 | 0 |

**Дельта поточної композиції, не автоматичний PASS нового SHA:** #791 PE parser verifies mapped RT_MANIFEST, rejects truncated/overlapping ranges and decoy XML; 205 donor-reported synthetic tests, not independent executions on this SHA. #802 OCR pack job lifetime/settlement and bilingual selector, 53 donor-reported tests with fake wx. #794 backup modal scope/identity, explicit choice and localized receipts, 178 donor-reported tests with fake wx/storage. All donor evidence is distinct from full-tree qualification. New [diagnostic CI 46737107790](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46737107790) uses same product tree at diagnostic commit `c54a4281d904d417690be8ef9b09b0a60fdf78a2`; Linux job 142963861152 runs 4 component files plus 5 integration route files, Windows job 142963860670 runs exact real installed SAPI case with mandatory zero skips. **DONE — both diagnostic jobs SUCCESS** (2026-12-01 20:24 UTC). Exact source/product-tree checks and dependency installation PASS in both jobs. Linux 9/9 suites, 764 PASS, zero FAIL/SKIP; Windows Server 2025 actual installed SAPI case 1 PASS, zero FAIL/SKIP (pytest 6.26 s, JUnit assertion exactly one named case without failure/error/skip). 765 total executions on this source; 53 route tests repeat prior suite identities, 711 new component checks and one previously skipped native SAPI case are additional. No final installer/build, no actual NVDA or user recordings. Actual local SAPI generated nonzero WAV and refused two wrong token/identity requests; selected voice/language not logged, no listening or cloning quality claimed. Historical Linux ci_check skip remains a truthful prior result, not erased.

| Exact new-source suite | PASS |
|---|---:|
| tests/ui/test_res13_ocr_job_lifetime.py | 53 |
| tests/packaging/test_res14_pe_admission.py | 205 |
| tests/ui/test_res13_ocr_selector_locale.py | 275 |
| tests/ui/test_backup_dialog_accessibility.py | 178 |
| tests/e2e/test_academic_workflows.py | 4 |
| tests/e2e/test_academic_workflow.py | 6 |
| tests/e2e/test_audio_cli.py | 6 |
| tests/e2e/test_research_workflows.py | 5 |
| tests/audio/test_production.py | 32 |
| tests/audio/test_engines.py::test_actual_installed_windows_sapi_voice (Windows Server 2025) | 1 |

Linux command: `python scripts/ci_check.py --jobs 2 tests/packaging/test_res14_pe_admission.py tests/ui/test_res13_ocr_job_lifetime.py tests/ui/test_res13_ocr_selector_locale.py tests/ui/test_backup_dialog_accessibility.py` (711 PASS) and `python scripts/ci_check.py --jobs 2 tests/e2e/test_academic_workflow.py tests/e2e/test_academic_workflows.py tests/e2e/test_research_workflows.py tests/e2e/test_audio_cli.py tests/audio/test_production.py` (53 PASS). Windows command: `python -m pytest -q -p no:cacheprovider tests/audio/test_engines.py::test_actual_installed_windows_sapi_voice --junitxml=res15-windows-sapi/native-sapi.xml`, followed by explicit no-skip JUnit assertion. Linux [artifact 15536731767](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46737107790/artifacts/15536731767) SHA256 `9b5c12c999da95ca1d719de8ace8b8a0908ca61ac7d97c1de5d39acd30305aad`; Windows [artifact 15535932755](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46737107790/artifacts/15535932755) SHA256 `b5c64e8a841f62a8b81163b4e193c77b0ca1ab92b5465eeb869f02621241d9ff`. [Stacked draft #803](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/803) preserves #790 and canonical branches. Direct local clone failed DNS exit 128; no local full suite.

| Direction | Current evidence and remaining action |
|---|---|
| 1–3 | Previous voice/reader and production CI confirmed; native SAPI 1 PASS on new source, actual professional cloning/listening remain open. |
| 10 | #802 exact UI composition; previous document and import suites all executed. New OCR job/selector tests 328 PASS with controlled wx; real varied OCR accuracy remains separate. |
| 11–13 | Synthetic document→library→search→citation 15 PASS repeated on new source. |
| 15 | #794 exact source composition; 151 import/worker and 7 reading backup cases on previous source; 178 new backup modal component PASS; real complete recovery graph remains open. |
| 16 | OCR and backup dialog translation/settlement 506 component PASS (controlled wx). Native keyboard/UIA/MSAA/NVDA NOT_RUN. |
| 17 | #791 exact PE probe composition; 205 synthetic PE tests PASS on new SHA. Authenticode, installed native execution, rights and rollback remain NOT_RUN. |
| 18 | No new per-language acoustic/OCR/ASR/translation/search qualification. Ukrainian/English interface claims separate from executed component tests. |
All 18 final rows remain OPEN. Full integrated suite, 144 historical MP3 geometry failures, actual new-source cloning, independent listening, complete language catalog, native interactive Windows/NVDA, signed delivery and rollback not closed.


## Результат свіжої конвергенції — фактичний CI та виправлення тестів

[CI 46727527584](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46727527584), job 142929527919, diagnostic `b43eb682ab7074482ab8b933255be32d9d74c9d5`, exact product source `0af2e85c9b4a8c79c9f543240169e29ec251e8c2`. Exact parent and product tree assertions PASS; 26 suite receipts: 22 suite PASS, 4 FAIL, 8 planned worker suites NOT_RUN because preceding voice step failed. Totals: 3258 junit passed, 9 failed/errors, 1 skipped (actual installed Windows SAPI; Linux runner), subtests not added. No gate relaxation.

- 12 voice/reader/UI/backup suites: 300 PASS, 9 failed/errors, 1 skip. 8/12 suites PASS. Reader live speech 50, source boundaries 20, reader lifecycle 34, UI live reading 27, live reading backup 7 PASS; voice profiles 26, OmniVoice final admission 31, voice final admission 42 PASS.
- 9 document component suites: 2905 PASS, zero fails/skips.
- 5 synthetic integration route suites: 53 PASS, zero fails/skips, including 32 production (real FFmpeg scene/stems/subtitles/cache, selected takes, effective segment limit, multilingual cached chunks), 6 audio CLI, 15 academic/research. No actual cloning or manual NVDA inferred.
- 8 worker/publication/format/crash suites: NOT_RUN in this CI; prior 151 PASS remains attached to `496250e46477a33db8cb7005e8067d1a0b5ff765`.

| Reproduced issue in current CI | Exact place | Patch commit; recheck pending |
|---|---|---|
| 4 OmniVoice setup errors: Linux sys.executable is a symlink; strict local_path correctly rejects it | tests/audio/test_kx47_omnivoice.py: enrolled fixture | `90eaa091e5d37fe3f23fb0f0e471d5666520a17d`: test supplies resolved interpreter; no production policy relaxation. |
| 1 synthetic native SAPI token/identity case rejects Linux launcher symlink | tests/audio/test_engines.py: test_native_sapi_fallback_keeps_normal_token_identity_and_renders_exact_voice | `eafc0c74ea62295f0b4d1255b47c744d4f6906ed`: fixture uses regular executable for identity, no production security change. |
| 3 managed-alias cases: obsolete admitted fixture does not accept publish callback and fake synth produces no PCM | tests/audio/test_res01_managed_admission.py: alias | `adf8107e25e76134a636330ada631078870a2e7e`: fixture produces WAV, accepts publication and checks output; strict source implementation untouched. |
| 1 managed UI case: selected profile was never re-reviewed, so intended explicit-language gate unreachable | tests/ui/test_managed_voice_profiles.py: test_installed_voice_review_uses_composed_registry_base_and_explicit_language_check | `47ea78549415e1d4cd4af35da38138aabfad33e4`: execute selection/review worker, check exact reference SHA before binding. |

The four changes are committed test-fixture reconciliations, not yet proved fixes by rerun. Actual installed Windows SAPI remains NOT_RUN here, mandatory skip still fails ci_check.py. [Follow-up CI 46728362037](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46728362037), diagnostic `b69103343dcf1306637378a8eaeec66cba09debe`, source `47ea78549415e1d4cd4af35da38138aabfad33e4`: in_progress at last observation. Worker group now runs independently after successful provisioning even if voice step fails. No final app build/install. PR [#790](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/790) remains draft; no merge. All final direction gates OPEN; test source evidence is not final native/acoustic/language quality evidence.

## Цикл 2026-12-01 — конвергенція зі свіжим робочим HEAD і завершені CI

**SOURCE COMPOSED; exact-source CI EXECUTED (22/26 executed suites PASS; 4 FAIL; 8 NOT_RUN).** Робоча гілка змінилася після попереднього циклу: новий HEAD `cd79a68cb738df8bef50d9c039be424cb25c9f7f`, 7 комітів від `72e6a5c066e3ed791d8d97134aefd65510379d12`. #778 `37cc23412da0fa0167d357df39efb67bd2b64226` був 251 commits ahead/7 behind, а не поточний робочий HEAD. #99 merged; #152/#173/#199–202 open. #251 open, mergeable false на момент перевірки. Нову гілку створено від свіжого HEAD, не змінено main/carr-library/resonance/cloud-handoff. Merge commit `0af2e85c9b4a8c79c9f543240169e29ec251e8c2` має обох батьків; повні recursive trees не truncated. 2 032 нетеревних path/mode/blob записи збігаються з очікуваною композицією, рівно 21 змінений шлях щодо #778 (12 exact fresh blobs, 9 reconciled), без незапланованих змін. Root AGENTS.md перенесено без змін із робочої гілки разом з її новим [реєстром виконання](../WORK_STATUS_UK.md); це збереження чинної політики, не нова зміна політики RES-15.

| Узгоджений контракт | Доказ source composition; runtime нового SHA NOT_RUN |
|---|---|
| EngineRegistry | `3d0d94466e1f6ae1a551ece0212d84b1c9975c95`: optional per-voice segment limit через чинний cancellable _invoke, сувора числова межа. |
| OmniVoice profile | `d98cac43b3f95758aea1149f4a324d4a23f60629`: legacy/v2 portable binding, збережено owner consent, content revision, verified reader, cancellation, retained parent identity і publish_noreplace. |
| Studio production | `13fb64896f02124883ecc0412c8704ed9d20484b`: segment limit helper, effective limits only on synthesized long lines, retained combining-mark split revision, role/stem/loudness/asset identity. |
| Managed voice | `e04ecbeb5376bf475d18b0ceb91faa7f7289525d`: exact admitted voice delegation, збережено strict language/PCM publication. |
| Reader | `bbb2b6ce35992680e9aff035fbf5c89429ceae18`: стійка мова в межах розбитого utterance, resolved-language policy (unassigned explicit language fail closed), bounds 1..MAX, release route only after completed cursor. |
| Registry | `7f6f2d9f978c2aeedfe8b37e6cd63396316fe90b`: portable v2 registration retains exact local manifest validation. |
| Reader UI | `e52a57d7ba30fd14be4996a31338795aeb1a0551`: retained explicit unassigned-language refusal; per-voice supported controls and playback settings. |
| Production/reader tests | `0fff9a0bd6147de3bb946fefce0b3abb2967060f`, `a37fe8cdb274e438e119e8814866bc6ddee69055`: old candidate tests retained, new base hunks applied exactly. |

**DONE (перевірка журналів, не фінальні gates):** [CI 46718038591](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46718038591) job 142895450585 success, diagnostic `b38236a3d39c9e2ff985f5dc9f1d4d4020fa2596`, verified product source `bf345714a29481c4a4f11fa09ab522deef025bed`: OCR presets 283, runtime signals 104, 387 PASS, 0 fail/skip. Provisioned distro Tesseract + eng/ukr/slk; fixed previous mandatory skips without relaxing gate. This is inventory/control evidence, not acoustic or pinned OCR accuracy.

**DONE (перевірка журналів обох synthetic source routes):** [CI 46719592666](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46719592666), job 142901042585 success, diagnostic `65612f6ce7aaaed5870f718e753e2790e4cc2ff9`, exact product source `496250e46477a33db8cb7005e8067d1a0b5ff765`: 22/22 suite receipts, 3107 PASS, 0 FAIL, 0 SKIP. 8 worker suites 151 PASS; 9 components 2905 PASS; 5 routes 51 PASS. 387 OCR tests in the earlier CI are repeated here: do not sum them as distinct cases. Command uses existing `python scripts/ci_check.py --jobs 2 <paths>`, exact source product tree assertion passed; no final build. Subtests not added to totals.

| Test file | PASS |
|---|---:|
| tests/e2e/test_import_worker.py | 11 |
| tests/e2e/test_import_batches.py | 20 |
| tests/e2e/test_import_scan_pages.py | 11 |
| tests/e2e/test_import_worker_publication.py | 34 |
| tests/e2e/test_pdf_review_cancellation.py | 4 |
| tests/ingest/test_res10_v5_receipts.py | 17 |
| tests/e2e/test_extended_document_workflows.py | 36 |
| tests/ingest/test_res10_batch_crash_matrix.py | 18 |
| tests/test_res10_scan_control_signal.py | 80 |
| tests/test_res10_metadata_cancel.py | 217 |
| tests/catalog/test_res10_catalog_admission.py | 60 |
| tests/extract/test_ocr_preset_boundaries.py | 283 |
| tests/citations/test_res10_encrypted_pdf_review.py | 1056 |
| tests/extract/test_res10_runtime_control_signals.py | 104 |
| tests/reader/test_res02_fragment_admission.py | 18 |
| tests/catalog/test_res11_catalog_report_boundaries.py | 15 |
| tests/extract/test_res10_epub_control_signal.py | 1072 |
| tests/e2e/test_academic_workflows.py | 4 |
| tests/e2e/test_academic_workflow.py | 6 |
| tests/e2e/test_audio_cli.py | 6 |
| tests/e2e/test_research_workflows.py | 5 |
| tests/audio/test_production.py | 30 |

Fresh branch register records Windows SAPI/player and real OmniVoice scene evidence at separate historical revisions. Do not relabel those as NOT_RUN historically, nor as PASS for this combined candidate. Listening, exact pack/rights, physical NVDA, actual signed build/rollback, full 135-entry qualification, 144 MP3 old-runtime failures and full combined suite remain open. No new language qualification, no final compilation or installation. Next: combined source CI (first check affected voice/reader/production + both routes), then full matrix and Windows qualification.




## Цикл 2026-12-01 — фактичний результат CI та наступна OCR-конвергенція

Робочий HEAD перевірено: `72e6a5c066e3ed791d8d97134aefd65510379d12`; #251 `ecdeadb24d25ef7d42c1f2215d4950a466dd2afb`; #758 `3f1f18fd33635466b1ee349ac1c37318e5bfb794`. Новий source `bf345714a29481c4a4f11fa09ab522deef025bed` — окрема гілка від #758, нащадок робочого HEAD. #99 merged; #152/#173/#199–202 open. Не перезаписувати їх широкими змінами.

[CI 46705387710](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46705387710), job 142849970435, diagnostic 204a0ec769f7d6e7040d0374e126f191337bfedd, exact product source 01787d3046879ba43fe023d25d5db3e002676d06: 30 завершених suite receipts, 2431 offline PASS, 628 loopback PASS; разом 3059 passed, 0 failed, 2 skipped (subtests не додано). Job FAILURE: gate відхилив два пропуски OCR inventory, хоча pytest exit 0. Пропущено test_real_local_tesseract_inventory та test_real_isolated_three_model_inventory. 16/17 offline suite PASS, 13/13 loopback suite PASS. Успішно 30/30 production після #716; попередні три провали FFmpeg не повторились на цьому source. G1 synthetic academic/research 6+4+5 PASS; audio CLI 6 PASS, real Studio 4 PASS, production 30 PASS. Не переносити ці результати на новий SHA. Full 975-file matrix, реальне клонування, слухова оцінка, Windows/NVDA, підпис і відкат NOT_RUN. OCR 28/30 native exact з попереднього циклу залишається окремим доказом.

```text
PASS: tests/research/test_res11_bibtex_depth.py: junit_passed=13, failed=0, skipped=0, pytest_exit=0
PASS: tests/storage/test_res12_finite_recovery_json.py: junit_passed=432, failed=0, skipped=0, pytest_exit=0
FAIL: tests/extract/test_ocr_preset_boundaries.py: junit_passed=256, failed=0, skipped=2, pytest_exit=0
PASS: tests/storage/test_res12_legacy_open.py: junit_passed=20, failed=0, skipped=0, pytest_exit=0
PASS: tests/storage/test_incremental_backup.py: junit_passed=39, failed=0, skipped=0, pytest_exit=0
PASS: tests/packaging/test_ci_check.py: junit_passed=41, failed=0, skipped=0, pytest_exit=0
PASS: tests/reader/test_res02_reading_state_cancel.py: junit_passed=13, failed=0, skipped=0, pytest_exit=0
PASS: tests/audio/test_res04_consolidation_settlement.py: junit_passed=364, failed=0, skipped=0, pytest_exit=0
PASS: tests/audio/test_res04_pcm_partitions.py: junit_passed=31, failed=0, skipped=0, pytest_exit=0
PASS: tests/reader/test_reading_desk.py: junit_passed=32, failed=0, skipped=0, pytest_exit=0
PASS: tests/audio/test_res03_subtitle_timing.py: junit_passed=1013, failed=0, skipped=0, pytest_exit=0
PASS: tests/e2e/test_academic_workflow.py: junit_passed=6, failed=0, skipped=0, pytest_exit=0
PASS: tests/e2e/test_academic_workflows.py: junit_passed=4, failed=0, skipped=0, pytest_exit=0
PASS: tests/e2e/test_research_workflows.py: junit_passed=5, failed=0, skipped=0, pytest_exit=0
PASS: tests/e2e/test_audio_cli.py: junit_passed=6, failed=0, skipped=0, pytest_exit=0
PASS: tests/audio/test_res04_silent_sidechain_master_matrix.py: junit_passed=126, failed=0, skipped=0, pytest_exit=0
PASS: tests/audio/test_production.py: junit_passed=30, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_local_budget_review_handoff.py: junit_passed=21, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_durable_review_handoff.py: junit_passed=17, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_local_wire_budget.py: junit_passed=49, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_proposal_authority.py: junit_passed=17, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_music_profile_admission.py: junit_passed=153, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_real_loopback_review.py: junit_passed=10, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_review_voice_loopback.py: junit_passed=4, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_script_disk_budget.py: junit_passed=276, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res09_gateway_loopback.py: junit_passed=18, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res09_runtime_probe_wire.py: junit_passed=4, failed=0, skipped=0, pytest_exit=0
PASS: tests/assistant/test_res06_real_studio_production.py: junit_passed=4, failed=0, skipped=0, pytest_exit=0
PASS: tests/loopback/test_translation_local_adapter.py: junit_passed=40, failed=0, skipped=0, pytest_exit=0
PASS: tests/loopback/test_local_planning.py: junit_passed=15, failed=0, skipped=0, pytest_exit=0
```

Композиція на новому source:
- #746 delta 6ffefb98e44f9426e90861c7659638271bd1b39c → 4a2c5deccf4c23ef2d527efdfdd67626ff7fce1e: один test blob, попередній 4baae25b39412fd87a9a826d5a1f88ea2338ae5a ідентичний target; новий 1131d7f93f2ca481d04a798da4a6acf365f1798a, +68 lines, 25 тестових сценаріїв public preset roundtrip та contention. NOT_RUN на новому source.
- #772 donor 1ef6b8b65965f864a8396479b596f307fc1367de: runtime preimage f64119eafb56e585a4391ceb88190633eeccbcde ідентичний target, exact after fe3b0bccea8f35ec332b4601e6fc954fa1855d48. Дві стрічки preserve InterruptedError/TimeoutError перед OSError sanitization; test c1360c6db00ac29c15466222bbe1ff0a33b7c3f3 був відсутній, точний blob підтверджено. Donor повідомляє 104 component PASS (32 baseline FAIL); не є незалежним тестом цього циклу. Новий assembled pytest NOT_RUN.
- Compare #758 → new source: 3 product paths (2 modified, 1 added), 0 deleted, 0 outside. Змінювати лише окрему diagnostic branch для підготовки Tesseract + eng/ukr/slk; не послаблювати правило відсутності SKIP, не називати distro models pinned qualification.

Всі 18 final gates OPEN. Заявлені й виконані мовні можливості не змінено. Незакрита дія: перевірити обидві OCR suites на новому source із локально доступним Tesseract/моделями, повний integrated suite та попередній MP3 gapless blocker. Нативний Windows/NVDA, реальні голосові моделі, підпис/відкат — окреме приймання.

### Продовження цього циклу: незалежне фізичне приймання та узгодження ще п'яти кандидатів

Фінальний source цього циклу `496250e46477a33db8cb7005e8067d1a0b5ff765` на гілці `resonance/res15-ocr-ci-evidence-3f1f18f`; PR [#778](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/778). Загалом сім компонентних дельт: #746, #772, #737, #763, #740, #720, #698. Compare від #758: 18 paths включно з матрицею, 7 new test paths, 11 modified (разом з матрицею), 0 deleted, 0 outside carr-library. Для п'яти наступних комітів повний recursive tree перевірено перед публікацією: лише заплановані path/blob/mode зміни, без перезапису сторонніх файлів.

| Донор | Доказ композиції / незакрите виконання |
|---|---|
| #737 c17a91ab64a4df3f316166bb3d94136a498997c2 | Exact source preimage 0c956bd55870a5c4ae5684e47509c60c2c7811c4 → 7e9111a7b8981b86a24af819073069cca9d8cf57; test 73a9329b1a818ef0d7d6260aa68f2164ebe07d3b; local 15 PASS, baseline 8 FAIL/7 PASS. |
| #763 250fac8a542f451a7d89347b538ce30f9b67a560 | Точний preimage validate_fragments 4396 chars збігається; замінено лише цю функцію (4914 chars), збережено решту файлу. Assembled blob 18623132ff96b5d3cf871749a76116557cadd1a1, test d0ea66c9e8f29f7f49aa93044fc97ce16a986a2e. Перевірка повної інертної селекції до I/O, фіксовані offsets; source composed, донор 18 PASS, не наш новий тест. |
| #740 61f9554517425c7ae94b5c1cbce157c510f4e633 | Єдиний context replacement, preserve EpubError/InterruptedError/TimeoutError, assembled 187cd1aff490215e2fb54fed688e4caca82ee400, test 163f12c4eb9d4591439bad4afa6b58f3e76b2fd1; donor 1072 PASS not transferred. |
| #720 f4bd1eeef4c426b4e1efb43ef4ad5343507d6930 | Чотири точні context replacements, кожен відтворює donor from base і застосований рівно один раз у target. epub_metadata f006f38332eac1544345f0e384d684c0f0ea5257; metadata_preview 300732fcc195d6a30dcc1c190eea3b5cc2eb2542; office_archive 0985601eacee5c16377bf0f92cf2cc3a29573cb5; batch_scan fdcccfcf0947d1907dbd29a8c44d50ce44c9d95c. Two exact test blobs 9379538eaf5789aee7ee54bb26e5cd5cf55adf4d and 17cbf331305cb1259e8c51e3d31ba94ac12c7158. |
| #698 f1a36ba003f27f678e94bb4a57e592816dbcbd47 | PDFium security handler guard before rasterization, preserves prior #666 cancellation. Exact assembled blob 0a0120f88775a4262e1d9cbaa0af3f4a4f0b0263 (matches reviewed donor's assembled identity), test 0312542e4045d0ce46df1e85112ed585716c1a33. Local physical PDF matrix below. |

**Незалежні локальні перевірки цього циклу: 561 PASS (18+15+528).**
- OCR inventory: Linux Tesseract 5.5.0, 161 advertised model entries (not 161 qualified languages). Exact ocr_languages.py blob 9d2577bd48bd07fd5c8b320ffc289ea1d88882f6 unchanged from bf345714; excerpt length/FNV1a32 error class 110/601f9035, valid_model_code 391/719b8eaf, parse_language_report 2198/2c82716f. 1 real full inventory, 7 isolated nonempty subsets of eng/ukr/slk (both relative and absolute model roots), 10 adversarial report mutations. 18 PASS. Local model hashes eng 7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2, ukr d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b, slk fbcc400a9c74c6a13d922fcb1211b655d1b165387b675ed75cd2dbd756b974a5. This is native inventory/contract evidence, not OCR text accuracy or full suite.
- Catalog reports: 15/15 after, baseline 8 FAIL/7 PASS, real SQLite synthetic workspace tables. Exact test Git blob verified. Exact _WHITESPACE, _SCOPE/_STATES, _Budget excerpt length/FNV1a32 before 154/4fe67c2d,2602/bfea5e96,1263/2658fdb1; after 154/4fe67c2d,2611/e972c776,1260/10cd5db7. Leading NUL no longer hides nonblank pages; huge timeout rejected and falsey callback preserved. Full DB route separate.
- PDFium policy: 528/528 independent cases, 132 distinct real two-page PDFs (264 physical pages); 3 synthetic content kinds × 4 rotations × (plain + 5 encryption algorithms with empty or nonempty user password) × 2 pages × 2 renderer entry paths. Exact renderer excerpt before 1377/a2fb16b4, after 1709/bc433d97. Baseline accepts encrypted page in 360 cases (empty-password byte/held and nonempty-password held), new guard rejects all; 48 plain page/entry fingerprints unchanged, 120 password-required byte-path native rejections unchanged. All original SHA-256 unchanged. Native versions pypdf 5.9.0, pypdfium2 5.8.0/PDFium 149.0.7825.0, cryptography 46.0.4, ReportLab 4.4.9. Not full attestor, actual independent reviewer, pinned distribution, or OCR accuracy evidence.
- Local reproduction: `cd /mnt/data/res15-ocr-inventory-evidence && sh reproduce.sh`; `cd /mnt/data/res15-catalog-report-evidence && sh reproduce.sh --baseline`; `cd /mnt/data/res15-pdf-policy-evidence && sh reproduce.sh`. Archive `/mnt/data/res15-dec01-convergence-evidence.zip` with source fragments, tests, receipts, hashes. These are excerpt-level tests, no full checkout.

**Additional actual donor CI:** [46693894101](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46693894101), diagnostic b6248a85252414e3b53996d147e65b1fe2cf6f3e, job 142808457392 SUCCESS. Verified logs: 151 PASS across 8 worker/publication/batch/format/receipt/crash suites + 1413 PASS across 4 cancellation/catalog/encrypted PDF suites = 1564 PASS, 0 FAIL, 0 SKIP. This diagnostic composes #720/#698 on prior #251 snapshot; do not transfer to source 496250e46477a33db8cb7005e8067d1a0b5ff765.

**New diagnostics:** [46718038591](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46718038591), diagnostic b38236a3d39c9e2ff985f5dc9f1d4d4020fa2596 checks frozen bf345714 OCR source, Tesseract eng/ukr/slk installed as test deps, no relaxed skip rule, status in_progress / pending. First attempt 46717995283 failed diagnostic workflow, not product acceptance. [46719592666](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46719592666), diagnostic 65612f6ce7aaaed5870f718e753e2790e4cc2ff9 checks exact product tree of 496250e46477a33db8cb7005e8067d1a0b5ff765, 22 file suites incl. two synthetic routes, real OCR inventory, cancellation, encrypted PDF, reader and catalog. Status in_progress / pending. No new whole-source PASS until actual logs. Current full 975+ file suite NOT_RUN, all 18 final gates OPEN, previous MP3 gapless defect OPEN, 135-language modality matrix unchanged. Windows/NVDA, voice inference/listening, signature/rollback NOT_RUN. No final app build/install, canonical merge, private recording or paid API.

## Цикл 2026-12-01 — узгодження локальної студії, відновлення, OCR і BibTeX

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12` (прямий compare), #251 `ecdeadb24d25ef7d42c1f2215d4950a466dd2afb`, #736 `d3a85716c0e7be2a27cd54c7f6bd65b2a30016a4`. Окремий source `01787d3046879ba43fe023d25d5db3e002676d06`, branch `resonance/res15-recovery-ocr-bibtex-d3a8571`, tree `e01cab42df0aec1cb2f584f6fed7b6298cd2873d`. Прочитано всі 7 обов'язкових документів на робочому HEAD. PR #99 merged; #152/#173/#199–202 open; не повторювати широкі старі PR. Метадані base_sha PR і прямий compare мають раніше зафіксовану розбіжність; не підміняти base HEAD. Повний recursive tree без truncation: 1996→2024 leaf entries; 28 added,25 modified,0 deleted,0 outside product до документації.

### Реальні результати source CI, прив'язані до попередніх SHA

- [46693428395](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46693428395), diagnostic `95d440b2caf0d0ef816a389dfe765a5f3dca0d45`, source `7042d19d5eb49cd0e1f4dc32d2a06a933753e07b`, job 142806771515 cancelled. Прочитано 1460391 chars logs. У 14 pytest summary: 1727 PASS,3 FAIL,0 SKIP; 13 files explicit JUnit PASS (1700); останній production 27 PASS/3 FAIL, final gate summary absent. Успішно: storage legacy 20, CI packaging 41, reader desk 32, reader cancel 13, incremental backup 39, consolidation 364, PCM partitions 31, subtitle 1013, academic/research E2E 6+4+5, audio CLI 6, silent sidechain 126. Три production failures: test_generated_music_companions_survive_complete_render, test_mixer_revision_rebuilds_mix_without_regenerating_speech_or_music, test_music_cancellation_retains_engine_chunks_for_next_run (FFmpeg exit 8). Цей SHA перед #716, не переносити PASS або FAIL автоматично.
- [46697302664](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46697302664), #739 source `5de1c551ce9c54b9506829368bcfce38936aed47`, product tree `f228359a928d2478dc751acac04c5a288cbc112d`, diagnostic `750296ddb322de9e35b1dd4ac41ef67e893f0d40`: jobs 142820749804 (3.11) і 142820750188 (3.12) SUCCESS. Реальні logs: 24 per-file PASS summaries, 966 PASS,0 FAIL,0 SKIP на кожному; same 966 cases on two runtimes, not 1932 unique cases. Включено 4 real Studio production tests, local synthetic HTTP, actual Flite/FFmpeg 6.1.1 render, save/reopen, stems, repeat. Це підтверджує конкретний donor, не клонування чи реальний LLM, не повний маршрут поточного assembled SHA.
- G1 synthetic academic workflow 15 PASS та audio CLI 6 PASS на 7042d19; попередні реальні route evidence з 5184e83 зберігаються; повний маршрут нового source NOT_RUN.

### Інтеграція та незалежне локальне відтворення

| PR / immutable donor | Зміна і доказ |
|---|---|
| #745 `ac4496f7cf79a20a18dd91b8b96897a28dc48c9f` | 2 narrow hunks audio/jobs.py (blob effd98efcc5753c91a63bda0a1050718a3994f9d) та reader/narration_text.py (78318e3ab5bb2c8eac730fd524b9eaa460ec4c34); JSON exponent overflow (1e999) відхиляється через parse_float, не тільки NaN/Infinity. Exact test blob 1d52d958a56d1b3dd31d1491c4c85af49f71ca85. 432 local PASS, before 162 FAIL/270 PASS; real POSIX snapshot reads, controlled preadmission. Full graph NOT_RUN. |
| #744 `2a0c8fe28cd2ec3a80004d0b83ab199d55dd3a56` | Exact BibTeX module 070c92a9ef75e22cfd99ba4a39e08c977f87f1a0; cached expansion/inheritance depth enforced regardless of input order, 32 macro/16 crossref depth, identity/provenance unchanged. Exact test blob 6624db9e70415bceee1b6025e19a16c455a9edc7. Selected verified source excerpts: 13 PASS, baseline 4 FAIL/9 PASS; no full parser dependency/DB workflow. |
| #746 `6ffefb98e44f9426e90861c7659638271bd1b39c` | Exact OCR module 9d2577bd48bd07fd5c8b320ffc289ea1d88882f6, exact test 4baae25b39412fd87a9a826d5a1f88ea2338ae5a. Stage ownership, foreign-file preservation, path identity, NUL/surrogates and timeout validation. Source composed; adapted first 192 cases independently PASS on exact _write_presets excerpts (96 baseline FAIL); complete 258-case suite with real production dependencies NOT_RUN locally. Donor advanced to 4a2c5deccf4c23ef2d527efdfdd67626ff7fce1e after freeze (25 extra tests only, pending integration). |
| #739 `5de1c551ce9c54b9506829368bcfce38936aed47` | 3-way delta from #251: 44 clean exact paths, 10 already same, 2 conflicts ci_check.py / test_ci_check.py resolved preserving source import-root correction and deny policy. Explicit synthetic loopback allowlist 7→13, no broad network allowance. 46 paths changed,25 added/21 modified at composition. Current assembled suite not yet completed; actual donor CI above. |

Локальні команди: `cd /mnt/data/res15-finite-recovery && sh reproduce.sh --baseline` (432 PASS); `cd /mnt/data/res15-bibtex-depth && sh reproduce.sh --baseline` (13 PASS). Baselines executed separately, exact tests matched Git blob; excerpts length/FNV verified. Доповнення: `cd /mnt/data/res15-ocr-preset && sh reproduce.sh --baseline` — 192 PASS; before 96 FAIL/96 PASS. Exact _write_presets fragment identity before 1039/bf6bdf20 and after 1585/596a8390 (length/FNV1a32). Adapted first donor group, actual exclusive file creation, fsync, atomic replace, identity and cleanup, controlled path preadmission/schema boundary. 6 language orders × 4 shapes × 2 create/update × 4 fault modes. 637 component PASS,262 reproduced baseline failures; not 262 separate code defects. Linux Python 3.13.5 / pytest 9.0.2. No installed/native Windows claim.

### Нова реальна OCR перевірка (не імпорт або цитата)

`cd /mnt/data/res15-ocr-native && python run_native.py`: exact whole pinned_tessdata.py Git blob `13541a673d10fec4a9599879e7954ff90ec092e3`; Tesseract 5.5.0, installed fast eng/ukr/slk bytes match all source SHA256 pins, no downloads. 30 native calls on synthetic 300 DPI text images with DejaVu Sans/Noto Serif, all engine exit 0. Normalized text: eng 6/6 exact (234 chars,0 edits); ukr 4/6 exact (244 chars,3 edits, CER 1.23%); slk 6/6 exact (230 chars,0 edits); mixed all 6 orderings × 2 fonts 12/12 exact (1512 chars,0 edits). Two Ukrainian outputs substitute ґ→г, one also Ї→ї. Overall 28/30 exact,2 non-exact. No global language priority or model pin changes. This is measured limited OCR CLI/model-stage evidence, not full product or per-language acceptance; all other language modalities unchanged. Evidence JSON includes exact source identity, engine and font hashes, model receipts, text/reference and edit counts.

### Поточна перевірка source

[Run 46705387710](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46705387710), diagnostic commit `204a0ec769f7d6e7040d0374e126f191337bfedd`, parent source 01787d3; workflow checks unchanged carr-library tree, 17 offline suite paths and 13 allowlisted numeric-loopback files. At last observation checkout/setup-python succeeded; dependency provisioning IN_PROGRESS; tests NOT_RUN yet. Separate diagnostic branch, not in product PR. Full 975-file matrix current source NOT_RUN; direct local clone DNS failure. 18 final gates OPEN, previous 144 MP3 duration failures still open. Full local engine inference, native playback/recording, Windows/NVDA, signature and rollback NOT_RUN; no final build/install/merge canonical or paid API.


## Цикл 2026-12-01 — реальні міжмодульні регресії та наскрізні докази source CI

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий живий HEAD #251 `817d47d2d1f3fba9a380e160d537f8b11d03a870`; окрема гілка `resonance/res15-ci-contract-recovery-817d47d`; складений source `ebcbf10ef7a4094d3b372a99f99c2b0ea55755f8`, tree `4747be9d9bfa2e0b27554b76efbc8b29fd7b6365`. На кінець #251 перемістився до `ecdeadb24d25ef7d42c1f2215d4950a466dd2afb` (3 commits/4 RES-14 files, нуль перетинів із 20 нашими source/test paths); не перезаписували спільну гілку. PR metadata base_sha `e7a9223e54692c118bb811062fa46fc4f7d37ae7` відрізняється від прямого робочого HEAD, не підміняти. Перечитано AGENTS.md та всі шість обов'язкових документів (специфікація 51485 символів повністю). #99 merged; #152/#173/#199–202 open; #657 live_speech conflict still open.

### Фактичний CI попереднього immutable source
[Run 46679209562](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46679209562), diagnostic commit `5184e8368601bb01b243e173de26f084fcc0e2ed`, source `eac00a8e0adf96a197e54b09df14ddd620b8324d`, product tree `8927f744ef99a89252712734e5ceca2b3667c32d`. Розібрано per-file JUnit summaries усіх чотирьох jobs, дублювання шляхів між shards = 0. 617/975 унікальних файлів із результатами, 358 без завершеного summary. 547 gate-pass files, 70 gate-fail files (у тому числі обов'язкові skips); 15085 PASS, 373 FAIL/ERROR, 25 SKIP = 15483 result cases. Два jobs failed, два cancelled. Не переносити ці результати на новий SHA, не додавати до local counts.

| Job | Файлів | PASS | FAIL/ERROR | SKIP |
|---|---:|---:|---:|---:|
| 142755548137 | 242 | 5643 | 102 | 0 |
| 142755548295 | 242 | 5927 | 51 | 21 |
| 142755548329 | 63 | 2064 | 167 | 4 |
| 142755547647 | 70 | 1451 | 53 | 0 |

### Докази обох маршрутів — історичний source, не фінальний реліз
- Job 142755548137 підтверджує PASS `tests/e2e/test_research_workflows.py::test_explicit_pdf_review_and_revocation_fail_closed`: реальний synthetic PDF → LibraryApp.import_file → literal search → підтвердження сторінки → точна цитата «Reviewed railway history» → збереження evidence → revoke fail closed; retained original SHA256 незмінний. `tests/e2e/test_academic_workflow.py::test_academic_reference_roundtrip_preserves_source_evidence` PASS: текст UA/EN, каталог, пошук, цитата, bibliographic metadata, isolation, backup/restore без drift. G1 source route evidence на попередньому SHA; G1 current assembled / G2 mixed OCR / G3 semantic+held-out / G4/G5/G7 відкриті. `test_managed_ocr_import.py` 2 FAIL; не називати повний G2 PASS.
- Job 142755548295 підтверджує PASS `test_replacing_a_selected_take_reuses_other_line_and_preserves_subtitles`, `test_real_ffmpeg_multiscene_output_stems_subtitles_and_cached_resume`, `test_cancel_then_restart_reuses_sealed_speech` у `tests/audio/test_production.py`: synthetic ToneEngine, retained takes, 4000 frames stereo/8000 Hz, two chapters, stems, subtitle, cached repeat, interrupted journal/restart. Job 142755548137: `tests/e2e/test_audio_cli.py::test_actual_cli_plan_render_resume_preserves_source_and_exact_duration` PASS, реальний CLI, 2400 frames, stable source/output bytes and checksum-verified repeat (pause plan). Це взаємодоповнювальні сценарії, не один повний маршрут реального клонування; 3 production music failures remain in that run. Current exact full route, native UI and listening NOT_RUN.

### Підтверджені зміни
- `821239508331de187863c55a6a4872091b15a248`, `20645d93edc8ac11f756bbef4c69043f07fd5d12`: source-only ci_check PYTHONPATH includes both declared roots src and root; installed mode still strips source paths and loopback inheritance, test updated actual denial wording, new child-origin assertion. 12 historical legacy restore bootstrap errors; full suite rerun pending.
- `d4f742c4a8e449458045a13dfe8cd24c80e8e236`: -I incremental crash subprocess explicitly retains parent bootstrap origin and verifies exact module path, not ambient PYTHONPATH. 4 previous actual CI crash-boundary failures, local synthetic origin test only.
- `e8f6c1cec8c1d504d1112a0965f1763b17f8a444`, `5673f924215c5f26d41cdf2eec0f117fbf754537`: stale reader mocks pass cancelled and resolver kwargs; previous 3 + 2 failures. Full committed reader suites NOT_RUN locally.
- `c7eb1310751bc22723d34dd26382488ccf7e49ba`: prerequisite #500 of #608 missing from composition, exact donor `233853353db561f2a6d5bfe82ed1b80f0f114bcf`, file blob `085d47dd418a791ae326a4ddf8960c71854a16c9`. Replacing _asset→retained_receipts region yields identical whole donor; ExitStack verified_reader retains receipt + all three PCM identities. Cache-hit fsync settlement unchanged.
- `7f2d3cc5df087a6353bc39051274ce34fc3d0b13`, `70c8128b9e4960e1163fd3e4682a2382547a217b`: #663 timing source `076322f275d8aee10b0ad46c946b30df41387861` and regression blob `9a58f86b00a9e516dbd02474b5fae8168253f17b` exact, pre-change blob identical to previously reviewed source. 
- `f1c3d1f39f73f32fce8cf8839132d21f243c01c5`: Python3.11 wave does not admit WAVE_FORMAT_EXTENSIBLE, 18 historical failures at 96k. Test reads exact PCM via existing production parser and asserts byte completeness, does not weaken mastering criteria.
- `7042d19d5eb49cd0e1f4dc32d2a06a933753e07b`: move chapter boundary mutation fixture to actual verified_reader after immutable partitions admitted, not new early cancellation poll. Production unchanged.
- #716 donor `d3e26c8f8b9ac038cfa0a1a2dbcc4f08df20b18b` (depends on #695/#671/#644/#625): exact ten-path overlay, 4 modified + 6 new, no overlaps with our fixes. Current whole music blob `559341cf595dccce8db5d4a45dceadd2f0050968`, compatibility regression `6495cde107e450743d9b47d885510362851c8ee2`. Full recursive tree 1990→1996 non-tree objects, zero mismatches; no deletion/outside product. Music exit 8 in old CI used apt FFmpeg 6.1.1-3ubuntu5, modern file option unsupported. Donor selects existing legacy file option only for observed 6.x, no retry/inline fallback; retains modern 9.1 path, binary digest and durable publication. Native 6.1 on new source NOT_RUN; donor's historical 3016 PASS/36 FAIL/26 SKIP from #695 not added to own tests.

### Independent execution on Linux
`/mnt/data/res15-ci-contract-recovery/`: 324 new independent cases + 1039 fresh replays of prior subtitle suite = 1363 PASS executions. Before/after on newly reproduced groups: 126+7+2+4=139 nonpass eliminated in projections (not 139 separate code defects). Exact remote excerpt lengths/FNV1a32 verified locally: receipt 1742/50703a6d → 2380/94661507; wav_info 5172/52f7b408; PCM helper 497/0e7db4e9; split_master 2800/0ea8e5c2; music 2687/6272151b. Tests:
- `STAGE=before python -m pytest -q -p no:cacheprovider --tb=no test_receipt.py`: 126 FAIL,105 PASS exit1; after 231 PASS exit0. Real POSIX files, rewrite/replace restored times, hardlink, cancellation and WAV; controlled recipe/admission.
- `cd subtitle-replay; STAGE=after python -m pytest -q -s -p no:cacheprovider test_subtitle.py`: 1039 PASS, includes 336 FFprobe cues; current replay not additional unique test design.
- `STAGE=after python -m pytest -q -p no:cacheprovider test_ci_env.py test_isolated_origins.py test_partitions.py`: 8,4,4 PASS individually, prior 7,2,4 FAIL. Real external child imports and PCM file reconstruction; controlled fixtures, not full backup.
- `python -m pytest -q -p no:cacheprovider test_native_pcm.py test_music_filter.py`: 56 + 21 PASS individually; native FFmpeg7.1.5, 7 sample rates, mono/stereo, RIFF/RF64, exact samples, 14 paired filter renders and 7 version selections. FFmpeg6.1 and Windows9.1 not run.
- Focused diagnostic [46693428395](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46693428395), branch resonance/res15-focused-ci-7042d19, workflow SHA `95d440b2caf0d0ef816a389dfe765a5f3dca0d45`, tests earlier source `7042d19d5eb49cd0e1f4dc32d2a06a933753e07b` before #716. At observation source checkout/dependency provision success, 14 actual full file suites in progress; no available completed logs. Not evidence of final composed SHA.

No new language qualification: UI UA/EN, TTS, cloning, pronunciation, OCR, ASR, translation, search declaration/execution separate. Real inference/quality, physical keyboard, actual NVDA speech, signed delivery/rollback, exact MP3 and rights remain NOT_RUN/OPEN. All 18 final gates OPEN. No final build/install/merge canonical or paid API. Direct local git DNS unavailable, GitHub source CI available. 

## Цикл 2026-12-01 — межі читання, скасування атестації та локальні приймальні проби

Робочий HEAD за прямим branch API: `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий кандидат #251 `c44700217a88ebeee5f053213fe2cc199f2edcbd`; source `b092062b3e2be40de2a434e37051005a1ece7523`, tree `8bbfe0e276cbc0103ba4e6bb57533098efdaa587`. PR metadata окремо повернуло іншу base_sha e7a9223e54692c118bb811062fa46fc4f7d37ae7; прямий branch і compare погоджуються на 72e6a5c; не робити висновків про mergeability за цією розбіжністю. Повне порівняння нетрункованих дерев 1964 → 1972 non-tree records; рівно 15 змінених шляхів, 8 нових, 7 modified, без видалень чи змін поза carr-library.

| PR / frozen donor | Результат |
|---|---|
| #665 / `473f876634f57b450d7bd601c3b7b17cc10c7ddb` | 3 exact blobs: opt-in native OmniVoice acceptance script/docs/test. Actual model, permission and native run NOT_RUN. |
| #666 / `f15f6c1b82aa17f989364cb803b2f2b115ba5ee9` | 5 exact blobs: PDF, printed-label and TXT attestation propagate InterruptedError; full historical import/search/citation route NOT_RUN. |
| #674 / `21604a8897c03a6c950fd5aeba9848b9f248068d` | 3 exact blobs: ordered book review, single settlement, refusal and stale approval guards. Native wx and full production NOT_RUN. |
| #658 / `e78218acd7c5a045e8d970edfef0be4acaa62a3d` | 1 unique-context hunk on current live_speech.py preserves combining-mark guard; exact donor test blob. Composed module blob `42133174d0910084713331055e6e5aeb85dd41f4`. 222 independent selected-function cases PASS. |
| #661 / `69bd12e2454fd0cf7a168ca1d0c55f49ad07c3f3` | 4 unique-context hunks on current word_records.py preserve other wire changes; exact donor test blob. Composed blob `98f59df5ea9e30a1bd73b326ec93312c9f3a5777`. Native Word and exact full tests NOT_RUN. |

Independent local execution (Linux Python 3.13.5): current next_utterance exact excerpt before length/FNV1a32 1454/57bb93f4, after 2013/7d766025; composed GitHub source excerpt verified with same fingerprint. Controlled SpeechSelection declaration and actual Python regex/Unicode. 144 cross-line cases (6 separators, 4 multilingual pairs, 3 whitespace variants, 2 offsets), 48 quoted/CJK cases, 24 combining-mark boundary cases, 6 artificial size-limit decimal cases. Before 150 FAIL / 72 PASS (exit 1); after 222 PASS (exit 0). Not actual TTS, language detector, pronunciation or UI. Command: cd /mnt/data/res15-boundary-acceptance; STAGE=before python -m pytest -q --tb=no -p no:cacheprovider test_boundaries.py; STAGE=after python -m pytest -q -p no:cacheprovider test_boundaries.py. Donor counts excluded.

#657 and #663 remain pending: 3/12 base-context hunks of #657 conflict with current assembled live_speech (imports, combining-mark split, language routing); #663 all 3 broad hunks need reconciliation with existing subtitle/cache owners. Do not copy entire donor file. #99 merged; #152/#173/#199–202 open, unmerged; reviewed status only. Direct git ls-remote still DNS failure. No runs returned for c447002 by commit PR workflow lookup and branch listing; previous run 46646959410 source job cancelled. Full exact-source suite, both E2E paths, model inference, listening, Windows/NVDA, signatures and rollback NOT_RUN. Prior 144 MP3 failures not closed. No language qualification added: interface UA/EN, TTS, cloning, pronunciation, OCR, ASR, translation, search remain distinct declaration/execution fields. All 18 final gates remain OPEN. No final build/install/canonical merge.

## Цикл 2026-12-01 — фактичний аудит source CI, ASR та консолідація

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий кандидат `d1949c9d9a46b9685c3991c0f008d9ca2872db95`; source `2ba68be91b5024eba37498a3fd13bd250f609322`. Окрема гілка `resonance/res15-grouped-consolidation-d1949c9`. 
- #611 frozen donor aaacac9ab4fb00919de1b306035d2bee84699233: grouped ASR verification замінює накопичення нормалізованих текстів на streaming SHA256; exact composed blob 012b8f7fe8a6c0ab490518654bbcca3c5065d7f2, збережено cancellation/strict JSON/raw bytes digest. Donor regression test retained.
- #608 frozen donor 233853353db561f2a6d5bfe82ed1b80f0f114bcf: cache-hit consolidation settles fsync before rechecking receipt and PCM; cancellation at boundaries, before acknowledgement. Blob 0f79c8995868072afd9541a5306ca70402e4e9de; both donor test files retained.
- Metadata test fixture: package-qualified spec resolves relative import studio_dialog_language, without changing production dialog. CI runner: explicit numeric-loopback allowlist expanded from 2 to 7 reviewed synthetic files, unchanged NETWORK_POLICY. New runner does not by itself reroute the prior directory-based workflow.

Незалежні локальні сценарії: 4125 PASS (4017 ASR grouped validation; 72 cache-hit consolidation; 22 metadata fixture; 14 network-policy projection). До виправлень: 12 ASR failures; 60 consolidation failures/12 pass; 22 metadata setup errors. Це 94 відтворені nonpass, не 94 окремі дефекти. 4000 комбінацій ASR — параметризовані сценарії. Реальні файли, WAV, SHA256, fsync, Future, TCP localhost; контрольовані worker/verifier/wx. ASR selected_outputs та expectation звірено за FNV1a32; metadata production modules exact Git blob, локальний текст тесту не ідентичний Git blob. Network policy локально переписана проєкція незміненого правила. Full donor suites NOT_RUN. Linux /mnt/data/res15-grouped-consolidation; команди: python -m pytest -q -p no:cacheprovider test_grouped.py test_consolidation.py test_network_policy.py; cd meta_projection; PYTHONPATH=src python -m pytest -q -p no:cacheprovider tests/catalog/test_metadata_dialog.py.

Окремий історичний source CI [run 46646959410](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46646959410), snapshot a26a3b327c50fa71d0e82dea42dc68604b2de6ff, workflow commit 4a5e4433f0c2b6e5afefe7198b5963b3519b669b: CANCELLED, неповний лог. 3137 distinct node status lines: 3026 PASS, 51 FAIL, 59 ERROR, 1 SKIP. П'ять завершених suite summaries: accessibility 7/0, acquisition 200/0, catalog 560/22, conversion 151/22, assistant 1888/61/1 skip. Не додавати до нових локальних тестів. Підтверджені причини: 22 setup errors через bare module name; 52 offline-network refusals у 5 synthetic loopback files; відсутність OCR/LibreOffice/Pandoc provision; інші дефекти backup, execution, transcription потребують окремої діагностики. Не вважати весь CI завершеним. 

Зачеплені напрями 3, 4, 7, 11, 12, 14, 15, 16, 17: COMPONENT або SOURCE evidence лише для конкретних меж вище; фінальні 18/18 залишаються OPEN. Мовна матриця: нових доказів TTS, cloning, pronunciation, OCR, ASR inference, translation, search чи локалізації немає; Unicode test не є кваліфікацією мови. Повна source suite latest SHA, два E2E маршрути, native Windows/NVDA, інференс, слухова оцінка, підпис і відкат NOT_RUN. Попередні 144 MP3 geometry FAIL не закрито.

## Попередній цикл — безпечне читання, голосові референси, запис і підписане оновлення

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий кандидат #251 `b9541b38b6c31e9ac03047879bec807131765c22`; окрема гілка `resonance/res15-security-reader-recording-b9541b3`; складений source `5d6d44c1f6c00c44c18eb912ccd307cae84ddd8b`.
Коміти: `1f0d595e85ddc0a344e81a5e6d8480a58b08cfe4` (5 donor PR), `7729067aa12fa688011c2c5586e16f8d22552415` (ручне узгодження #606), `5d6d44c1f6c00c44c18eb912ccd307cae84ddd8b` (незалежні тести).
Звірено 1945 → 1960 non-tree записів, 23 змінених шляхів (15 нових), жодного видалення чи зміни поза carr-library. П'ять донорів застосовано строго як frozen-base delta; для всього дерева після композиції 1958 записів точний blob/mode/type PASS.

| PR / exact donor | Доказ та межа |
|---|---|
| #591 / `69ec4887b30dd386d7d3281dab703e191abbff30` | 12 шляхів, точне успадкування strict offline installer, provider, trusted publication і signed renewal. SOURCE COMPOSED; донорські тести не повторено незалежно. |
| #610 / `256138de4c4ebd5146f2d364c12527981fab2725` | 7 шляхів після #591, 4 з них перекривають попередні зміни. Retained binary snapshots, signed renewal exclusion, publication and transport. SOURCE COMPOSED; native Windows, actual TUF, release signature NOT_RUN. |
| #593 / `ad759e42222c9c05cee5ac12cad53e46d766aac6` | 2 шляхи, nonblocking reading-state snapshot, exact bounded read, fd closure. 44/44 exact donor tests independently PASS on assembled module. |
| #617 / `c515e6dbe097474e0d557f98e2b33bbae6284c1f` | 2 шляхи, reuse NativeLock for recording backup, directory identity and nonempty lock rejection. SOURCE COMPOSED; full recovery NOT_RUN. |
| #618 / `d94f7baa33408162399f8994af1e7e6713ce404c` | 2 шляхи, exact zero PCM rejection in OmniVoice reference, retained identity and speech cancellation. SOURCE COMPOSED; real inference and acoustic qualification NOT_RUN. |
| #606 / `13885c7af77ce0ae42e690582ade52cb370ede08` | Реальний перетин reading_state.py. Збережено bounded UTF-8/JSON guards, #593 snapshot and existing cancellation checkpoints, додано ASCII timestamp, cancellation propagation through _decode_bytes, _read and five mutations. 25/25 exact donor cases independently PASS. |

### Незалежна перевірка читального стану (не повний маршрут документа/цитати)
Linux Python 3.13.5, pytest 9.0.2, actual filelock 3.29.0, UCD 15.1.0, POSIX actual filesystem and subprocesses. Exact complete reading_state.py Git blob `ada140b39115589ba8dfb4dbea1aa3b0db8943e3`; prior exact blob `11c2600c844dac20951df1b088b3ea97389114e6`; direct dependencies writer_guard.py `2445a40f97cdb45bd590e64da415a18fae31ce54`, native_file_metadata.py `148a20112a70b0543d14782061c83a9426246a18`. Exact donor test blobs `27804dda29950a410def7bc863cd46b08b7e7eed` (44) and `25ed457173f4c5aa6862b773092a2b3806204c72` (25). New test `carr-library/tests/reader/test_res15_multiscript_state.py`, Git blob `93817e09745fc033e1a799628edc1014582a6029`.
- Candidate `PYTHONPATH="$PWD" python -m pytest -q -p no:cacheprovider test_res02_state_cancel_timestamp.py test_res02_bookmark_open_race.py`: 69 PASS, exit 0.
- Candidate `PYTHONPATH="$PWD" python -m pytest -q -p no:cacheprovider test_res15_multiscript_state.py`: 175 PASS, exit 0 (134 non-ASCII decimal serialization cases across 67 decimal alphabets and two fields, 17 invalid dates/types, 24 actual source/target sidecar transfer scenarios across labels and location kinds).
- Exact prior module with cancellation donor + independent suite: 88 FAIL, 112 PASS, exit 1. Candidate same subset 200 PASS (25 + 175). Total unique candidate checks 244 PASS (44 + 25 + 175); no duplicate baseline/replay count.
- Реальні файлові підміни FIFO/symlink/hardlink/replacement, нештатне закриття дескриптора, обмеження читання, скасування після знімка та першої позиції, Unicode names, збереження поточної позиції й історичної закладки, незмінність джерела, ідемпотентність імпорту. Не перевірено базу цитат, UI, native Windows or NVDA. Unicode decimal alphabets/labels НЕ розширюють мовний каталог TTS/ASR/OCR/translation/search.
- Локальний пакет відтворення Linux: `/mnt/data/res15-reader-cancellation/`. Публікація окремого тесту у репозиторії підтверджена Git blob.
- Прямий Git доступ повторно FAIL (DNS, exit 128). GitHub API read/write works. Full source checkout/suite and both full E2E paths NOT_RUN. Actual CI blocker: existing carr-audio/carr-windows PR filters exclude resonance/cloud-handoff; carr-v3-contracts push filter excludes resonance/*; current #251 has zero runs for prior head. Do not equate this with a green CI result. Source-only CI requires a dedicated reviewed trigger, without final application build/install.
- Не перезаписувати ще не узгоджені #565 native_runtime.py, #557 media_worker.py, #562 voiceworkshop_review.py, #611 supplied_asr_v43_bridge.py, #608 clip_consolidation.py and tests, #614 assistant/production.py. Після #618 окремо звірити #615.
- Acceptance rows 1, 2, 14, 15, 17, 18 updated by this evidence; all release verdicts OPEN. MP3 FFmpeg 7.1.5 prior FAIL remains at its own SHA, pinned Windows qualification NOT_RUN. Full 135 language qualification, source→citation, scenario→voices→scene→export→restore, real engines, native accessibility, signatures/rollback all NOT_RUN/OPEN.


### Додаткові завершені одиниці — NPZ, три звірені контракти і повний source CI

- #615, frozen donor `e68900191b41cafb417cc30600f760cd83d9d4bb`, два шляхи, exact source commit `4775cec460255ee075de9187fc07919499087fda`. Before blob `8b8ac009a66b9f21c9f4aeafdeccc09e68c3b3c4` → `00e867910fcb4e1dfbd815ac661220afe16f1a5b`. Повний незалежний тестовий blob `200c8e57e1e4e589a03aa1f1d88f2f7f52052953`. Реальний NumPy 2.3.5 + ZIP/NPY, повний openvoice_npz.py і paths.py, POSIX projection шести функцій jobs.py, точна константа MAX_PROFILE_BYTES, actual native_file_metadata.py. Команда `cd /mnt/data/res15-reader-cancellation/npz; PYTHONPATH="$PWD" python -m pytest -q -p no:cacheprovider test_openvoice_npz_dispatch.py`: before 48 FAIL / 268 PASS, exit 1; after 316 PASS, exit 0. Виправлено прийняття ZIP з довільним префіксом, який pinned NumPy loader відхиляє. Синтетичні числові профілі; actual inference/training/listening NOT_RUN. Збережено 2 формати ZIP, NPY 1/2/3, типи numeric, додаткову legacy metadata. Всього 560 distinct candidate test cases (244 reader +316 NPZ), 136 reproduced baseline FAIL (88+48), not distinct bugs. Нове дерево source: 1961 non-tree entries, exact blob/mode/type PASS; 25 змінених source/test paths від початкового кандидата, 16 нових, 9 modified; плюс єдина матриця.
- #557: `media_worker.py` current `7793babaff0604dd225b7ed7d720e44be77b86ac`, donor `078f4ded972c637ba019f708b95297ee4981b00d`. Обидва extent functions exact; усі додані рядки donor patch наявні; source/output validation in convert_item retained with newer FLAC/Vorbis guards. Обидва test blobs exact. SOURCE CONTRACT VERIFIED, no new runtime count.
- #562: current `voiceworkshop_review.py` `fdd12a4fdf18d496ee33494a5db66cf95815896d`, donor `82ec5b49e08beff1fdf19cc091c2eb3ec68f9d7e`. Усі додані рядки donor patch наявні; session/transcript/language duplicate policy and NFC/trim identity export retained; both tests exact. SOURCE CONTRACT VERIFIED; training NOT_RUN.
- #565: current `native_runtime.py` `ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa`, donor `fd88aac808129d95224b9badd6da94ffe499c3a9`. 13 other paths exact. Donor additions retained except stamp tuple extended by st_nlink; _runtime_files exact expected inventory and second seal strengthen original admission; _bundle_admission retains inner/outer manifest digest checks. SOURCE CONTRACT VERIFIED, native execution/signatures NOT_RUN. No reapplication or overwrite of these three PRs.
- Історичні PR #99 (merged), #152/#173/#199–202 (open, not merged) повторно звірено за GitHub API; не зливати повторно як цілі старі trees.
- Повний source CI blocker усунуто на окремій гілці `resonance/res15-source-ci-a26a3b3`, commit `4a5e4433f0c2b6e5afefe7198b5963b3519b669b`, workflow `.github/workflows/resonance-source-acceptance.yml` blob `6f35035de0f962ebfe2037cf377bb3e901dcb12f`. Compare з `a26a3b327c50fa71d0e82dea42dc68604b2de6ff`: лише новий workflow; product bytes identical to that frozen snapshot. Read-only permissions, exact branch filter, dependency-only preparation, reuse ci_check.py for offline source suites and numeric loopback. Ніякої фінальної компіляції чи інсталяції застосунку. YAML parse, shell syntax and embedded Python AST checks PASS. Actual [Actions run 46646959410](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46646959410): in_progress; dependency preparation completed/success; source suite in_progress/no verdict. 959 test files under tests + 3 bootstrap + 3 docs probes discovered in frozen Git tree; not number of executed test cases. Цей запуск не включає новий #615; повний CI PASS для latest source NOT_RUN. Нативний Windows/NVDA, обидва наскрізні маршрути з усіма реальними engines, повна мовна кваліфікація та підпис/відкат залишаються OPEN/NOT_RUN. Не переносити результат між SHA.


## Попередній цикл — узгодження паралельних кандидатів, PCM та compressed listening copy

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий інтеграційний HEAD `999f2a4b21bdc2db83adc4f9f7f1f1243bfcb76d`. Складений source `1ed003a1c393a73ea5478f189d618c1007bc471f`. Окремий кандидат: `resonance/res15-parallel-convergence-999f2a4`. 3 source commits: `f0912fd129ac330dc4172c245c8a91e0bf42fea3`, `247d9295cac44c7feb5e92dbbf8f8fd710692462`, `1ed003a1c393a73ea5478f189d618c1007bc471f`.

Перевірено всі три рекурсивні дерева Git (1858 → 1896 → 1912 → 1945 non-tree entries), очікуваний набір шляхів та точні blob/mode/type. 133 змінені унікальні шляхи: 87 нових, 46 модифікованих; 0 вилучень і 0 змін поза carr-library. 8 компонентних PR — SOURCE COMPOSED. #600 та #609 застосовано лише як дельти від їхніх власних frozen merge bases; не переписано новішу матрицю чи сторонні зміни.

| PR / frozen donor | Результат / межа доказу |
|---|---|
| #578 / `72e1d7ed2639d4e78f54196a8bc0fbcd8df175c1` | 25 точних шляхів: catalog exchange, RIS, bibliography, thematic search, semantic prominence and source admission, held-out fixtures. Full document → citation and actual MiniLM NOT_RUN. |
| #597 / `e6a19d24d634c5f260ac4ea9f9bbec7ba467b0a7` | 11 точних шляхів: local translation archive-pair admission, receipt/resume and wire response checks. Actual local model NOT_RUN. |
| #603 / `8bfbe789035b4a05cddddc85c5832e190f34d5ba` | 10 точних шляхів: bounded JSON write/read symmetry, strict batch journal, exact TXT source checkpoint. Full import/OCR NOT_RUN. |
| #604 / `af6694a9ceda86d35efbda77a036e6f4d23e5681` | 16 точних шляхів: job-owned UI control state, live menu and locale. Native wx/Windows/NVDA NOT_RUN; donor tests not independently rerun. |
| #600 / `811bf5cec1a9bbb74ffba30da5163895947c59fa` | 23 точних шляхів from merge base `a133eead2579f30034bb05584b5adf2170ba2dd2`: recovery, ZIP/ZIP64 geometry, component receipt, portable pending graph. Full restoration NOT_RUN. |
| #609 / `c8ffc9c0cff263aab7aa7eff2e683ccfea313a23` | 2 нові qualification paths from working HEAD. Exact probe Git blob `01a6514a86994bce97aef2b08862dcc6125bb26f` independently replayed on merged function projection. Old Linux FFmpeg FAIL; pinned Windows runtime NOT_RUN. |
| #605 / `f6f61b6c32c17af877265abdccb6e07633a97508` | 30 шляхів including measured peak guard and production recipe; shared ffmpeg.py composed, not overwritten. Actual neural music/render NOT_RUN. |
| #612 / `ec29998ed5de918c9d632dc9dcaee147e6a4361e` | 17 шляхів including PCM reference admission, numeric NPY semantics and voice profile cancellation; shared ffmpeg.py composed. Actual cloning/model/training NOT_RUN. |

Єдиний реальний файловий перетин #605/#612 — `audio/ffmpeg.py`. Два transcode hunks та чотири wav_info hunks окремо відтворюють точні donor texts; застосування в обох порядках дає ідентичний текст. Об'єднаний blob `55eed3602ac3f9cb4d588db99d7b9c79a0d80a14`: PCM16 default remains, explicit integer reference widths, complete RIFF/RF64 geometry, optional lossy attenuation in [-6,0] dB, lossless unchanged and ID3v2.3 chapter table retained. Інші 132 шляхи відповідають точним donor blobs. Цей висновок не є доказом проходження всього застосунку.

### Незалежна перевірка спільного аудіоконтракту

Linux Python 3.13.5 / pytest 9.0.2 / actual FFmpeg/ffprobe 7.1.5. Відтворено вибрані повні функції `wav_info` (5170 chars / FNV-1a32 26e7a72c) і `transcode` (3038 / 124a87bf) з точного merged blob. Контрольовані допоміжні адаптери verified_reader, retained input, process owner, destination/publication; фактичні файлові дескриптори, WAV/MP3/M4B і нативні codec calls. Не кваліфіковано справжній retained-reader identity guard, повну Studio, Windows або voice inference.

Команди в Linux /mnt/data/res15-parallel-evidence/:
- `python -m pytest -q -p no:cacheprovider test_parallel_audio.py -k 'malformed_reference or gain_admission or lossless_no_attenuation'`: 138 PASS (96 damaged RIFF references; 36 invalid gain values; 6 prohibited lossless attenuation), exit 0.
- `python -m pytest -q -p no:cacheprovider test_parallel_audio.py -k reference_geometry`: 168 PASS (7 rates × 2 channel layouts × 4 PCM widths × 3 frame counts; actual decoder geometry and PCM16 default), exit 0.
- `python -m pytest -q -p no:cacheprovider test_parallel_audio.py -k 'chapters_and_attenuation and RATE'` (RATE=16000,24000,48000): 12 + 12 + 12 = 36 PASS (MP3/M4B, mono/stereo, -6/-3/-0.5 dB, measured RMS tolerance 0.3 dB, Unicode titles/times, source hash), all exit 0.
- Initial unsharded invocation timed out; partial dots are not counted. Completed shards cover 342 distinct pytest cases, all PASS. The exact local test/harness files and raw logs remain in the evidence ZIP. Donor-reported counts are not added.

### Незалежне повторення відомого MP3 runtime blocker

`python run_gapless.py RATE` for 8000,16000,22050,24000,44100,48000; exact #609 probe, selected merged functions/controlled adapters. Each 72-case rate shard completed with exit 1 and JSON report; 48 PASS / 24 FAIL each, aggregate 288 PASS / 144 FAIL out of 432. All 432 source hashes unchanged, all 216 chaptered cases pass names/timing (max 0.5 ms), no transport/decoder errors. Actual decoded extra PCM frames: +1, +28, +29, +30, +45, +46 (24 cases each). 144 failing cases represent 72 distinct frame geometries across chapter mode; not 144 independent defects. No workaround that modifies canonical WAV/timeline or new codec backend. Pinned Windows 9.1 executable qualification remains NOT_RUN; the existing source-lock review is not executable evidence. Do not waive this release blocker for old Linux runtime.

Total independently executed distinct cases: 774 = 342 pytest + 432 native gapless; 630 PASS / 144 FAIL. Of these 636 involve actual codec decode/encode/probe (168 + 36 + 432), the remaining 138 are filesystem/admission checks. No newly established fix of the known gapless defect; only the source composition is completed and cross-contract tests PASS. Full checkout (DNS exit 128), full suite, both application E2E routes, actual voice/ASR/OCR/translation/LLM/music inference, listening, native Windows/UIA/NVDA, rights/signature/installed rollback NOT_RUN. 0/18 final gates closed. No language qualification added. No final compilation/install/canonical merge.

## Історичний цикл — глави, reader admission, голоси, ASR та відновлення

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній #251 `2583d565bec2e8075142becc9702ae4d7fbe94a5` (ahead 150, behind 0 від робочого HEAD). Складений source `8b7bb0ba9eeb8a179fe69ccbf78913d3bf319efa`. Окрема гілка `resonance/res15-chapter-reader-2583d56`. Три source commits: 00eae9f47c3bc5de3bd8ff247f1bba2b2dfdcb73, 5fb1b9b1d699fe0238783a474b7d1ae90762cfcd, 8b7bb0ba9eeb8a179fe69ccbf78913d3bf319efa. 32 змінених blob paths, 0 вилучень, 0 поза продуктом; звірено повні рекурсивні дерева Git (не truncated). 14 компонентних PR — SOURCE COMPOSED; 4 незалежні тестові контури, 472 PASS (389 нативних FFmpeg/ffprobe + 56 контрактів + 27 reader). Не переносити результат на інші методи або повний застосунок.

| PR | Результат / обмеження |
|---|---|
| #580 | Reader read_document: O_NOFOLLOW/O_NONBLOCK, safe open, close fd on wrapping failure; попередні identity guards збережено. 27 isolated POSIX PASS; baseline 1 FAIL / 25 PASS (FIFO watchdog), 1 deselected. |
| #570 | Stress preview: весь source passage, 24000 characters, попередні enabled-edit guards збережено. Повтор donor tests NOT_RUN. |
| #571 | VoiceWorkshop measurement: retained verified readers through worker and receipt validation; release before publish. Повтор donor tests NOT_RUN. |
| #582 | Speech PCM: reuse strict Studio wav_info and retained reader, compare geometry, full PCM read. Повтор donor tests NOT_RUN. |
| #581 / #555 | Four exact new qualification source/test blobs; dependencies score_observation, verify_pcm_observation, transcription_timing present. Actual diarization/repeatability or video inference NOT_RUN. |
| #568 / #563 | Scan lookup fail aborts whole page, rejection counters bound, monotone saved traversal cursor; preserve both changes in one module. Full import route NOT_RUN. |
| #595 | Metadata escape CR/CRLF and terminal backslash, ID3v2.3 chapter table, 255 MP3 admission limit, selective completed-run identity while retaining earlier mastering/clip/subtitle and segment revisions. 445 independent checks on verified functions (details below), full render NOT_RUN. |
| #544 | Voice-profile backup: exact donor source blob; retained catalog binding / late Stop. Full backup graph NOT_RUN. |
| #543 | Media inventory cancellation / library identity, preserve prior extent guards. Native player NOT_RUN. |
| #564 | ASR snapshot admission, bounded archived times and caller cancellation propagated across library backup; full restoration NOT_RUN. |
| #560 | Render inventory cancellation; avoid repeated composer identity hash, preserve auxiliary stem labels. Source composed; exact donor role set semantics match models.synthesis_roles. New full render tests NOT_RUN. |
| #558 | Reading desk bounded config/digest, streamed inventory and Stop checks; preserve prior NUL rejection. Final source equals exact donor blob e888079dc1147a05352a5b60a34281f1d6940856. Full document route NOT_RUN. |

Independent local Linux Python 3.13.5 / pytest 9.0.2 / FFmpeg and ffprobe 7.1.5:
- `python parallel.py metadata metadata_roundtrip 4`: 240 PASS, 4 shards, exit 0. Real ffmetadata demux, 20 explicit Unicode/escape cases x 4 positions x 3 rates, all chapter titles and frame boundaries checked.
- `python parallel.py encoding 'mp3_geometry or mp3_boundary or m4b_boundary' 4`: 149 PASS, exit 0. 140 MP3 geometry, 6 flat TOC boundaries (up to 255), 3 M4B (256/257/512). Strict independent ID3 reader and actual ffprobe, input WAV/metadata hash preservation. Before same 149: 132 FAIL, 17 PASS (v2.4 syncsafe extent parser, not blanket version mismatch). Before metadata 105 FAIL / 135 PASS. Combined 237 failing native scenarios now pass.
- `python -m pytest -q -p no:cacheprovider -k 'revision or admission or stop'`: 56 PASS; controlled plan objects, not actual ProductionPlan/render_project.
- `python -m pytest -q -p no:cacheprovider test_reader.py`: 27 PASS. Before without new stream-adoption test: 1 failed, 25 passed, 1 deselected; actual POSIX subprocess timeout at FIFO. Controlled POSIX metadata adapters, actual descriptor/files.
- Six chapter/transcode fragments and read_document matched remote final source via length/FNV-1a32 (non-cryptographic) and actual remote Git blob identities; final production additions do not alter these tested functions. First serial suite timed out, not counted; completed shard summaries are authoritative. Controlled boundary adapters for transcode and typed plan; no claim of full application execution.

Source files + tests on local Linux: /mnt/data/res15-chapter-acceptance/. Full checkout remains blocked by git DNS (exit 128). Existing component donor test files are included, not executed wholesale. Both end-to-end application routes, real model inference, independent listening, native Windows/UIA/NVDA, rights, signature and installed rollback NOT_RUN. 0/18 final gates closed. No language qualification added. No final compilation/install/canonical merge.

### Changed blob registry
| Path | Previous blob | New blob |
|---|---|---|
| `carr-library/docs/acceptance/RES03_CHAPTER_METADATA.md` | new | 75e531ad2412567778b244a25080b475857a9bb5 |
| `carr-library/scripts/qualification/res07/score_speaker_repeatability.py` | new | 632ef35cfa864370a6d3265a2ad31c38c052d299 |
| `carr-library/scripts/qualification/res07/score_video_observation.py` | new | d1dfb77980e66ea8bf6af900a62dae09a43c6d6c |
| `carr-library/scripts/qualification/res07/test_score_speaker_repeatability.py` | new | b6b445daae54c3d4959e60710134003611a5845e |
| `carr-library/scripts/qualification/res07/test_score_video_observation.py` | new | e7442840e02299e96fca8f3437f4307d149e381f |
| `carr-library/src/carr_library/audio/engines.py` | bbaa173031c271561496895810307a5f4233ed1b | 28e5d340e198c958fc70631939b16f434de69e74 |
| `carr-library/src/carr_library/audio/ffmpeg.py` | fdb36a28cd9ecc641a5a1aa2ccc8adacb3950a7b | 3aae0b63eae995b7f102d341f87d9e97bb7c311b |
| `carr-library/src/carr_library/audio/media_conversion.py` | 9fdd6d1875f7533434a098d844ad75ce7a5bf7e6 | 1ab9fe95512ad39addc2c9a6ea64c99120ed8b8f |
| `carr-library/src/carr_library/audio/production.py` | 12dcb05a499dd3ca56b7a32627309de23ea57d0b | 6169d8fb99e3bff39a7eccf5d5e9544d997878ba |
| `carr-library/src/carr_library/audio/voice_profile_backup.py` | 7dd2313e209cb1e476a21dda7e4a6583c242bc0e | 05069e9a17d2adfb8fe8e8faa999d730045dd331 |
| `carr-library/src/carr_library/audio/voiceworkshop_review.py` | 60ab7059cdf182c8d6139121e53673bfa94b796d | fdd12a4fdf18d496ee33494a5db66cf95815896d |
| `carr-library/src/carr_library/ingest/scan_pages.py` | f6c9b91cade5a42ff3aee2287bf454df1f310985 | c72e4b19464a1f012cdf56be05863b9b1d90c5a1 |
| `carr-library/src/carr_library/library_backup.py` | de21741fb2172ea0ce040d10d606045879e479cd | 3f354851849c1ce811da6b34511bc5932fc4a698 |
| `carr-library/src/carr_library/reader/narration_text.py` | 9ba4c3dd48580bc840f308eedcc2fe15bc7dfe5a | 6c03939853368fc60a9ea4f017fe5db766439829 |
| `carr-library/src/carr_library/reader/reading_desk.py` | 7b8461b6a117a05c7675b0dc8e010c8d2bb0eec5 | e888079dc1147a05352a5b60a34281f1d6940856 |
| `carr-library/src/carr_library/reader/speech_normalization.py` | 70cb5d6d745706a486c2dd4549163204e2f62adb | b20089694c61d64ba990d0cdfd42dead12c7f712 |
| `carr-library/src/carr_library/transcription_backup.py` | 7a97afab3f307d0933e505422a54f9f95897bec2 | 87e39324542a07b33e75fdfdb21bba8edd7c02e8 |
| `carr-library/tests/audio/test_omnivoice_pcm_admission.py` | new | 6f0e5c85cdd4deda521c2c501fda8cc6c6fdd8d9 |
| `carr-library/tests/audio/test_res03_chapter_metadata.py` | new | 5059e6ebcd45eeb17e34d110c76cbd141a46de5c |
| `carr-library/tests/audio/test_speech_pcm_container_contract.py` | new | 11bd0fab99ef119e9000613c254d7ad51ef3f592 |
| `carr-library/tests/audio/test_voiceworkshop_measurement_fence.py` | new | e4cb31d3a09ec507035927f0325ddf9bc2f46511 |
| `carr-library/tests/ingest/test_res10_scan_lookup_integrity.py` | new | 91b9fbe4e831c508cae6727b0b50ebe0a5f583a8 |
| `carr-library/tests/ingest/test_res10_scan_progress.py` | new | 8a7d4de74baba9bf7b01eb5cfab7de6f88f08076 |
| `carr-library/tests/reader/test_res02_desk_admission.py` | new | c4a752f5f98cb64c67e2177ab4b0d8cf11298a58 |
| `carr-library/tests/reader/test_res02_document_open_race.py` | new | 6d5c643e226ad8d8f2c9dcbe5904694d73d897cd |
| `carr-library/tests/reader/test_res02_stress_preview_binding.py` | new | e10bdbe94870d36ab4ba95c0dcb84ea3fee9d575 |
| `carr-library/tests/storage/test_res12_transcription_admission.py` | new | ddf3726bfd364bc984167cd71fed4d9b0d4f96e0 |
| `carr-library/tests/storage/test_res12_transcription_crash_links.py` | new | a7235a9c5b4d3f69ab283dc8907dbbb056b9fb7e |
| `carr-library/tests/storage/test_voice_backup_catalog_admission.py` | new | eb2aaa4bcccbbc20a0b12bafee3b67b1bebf9132 |
| `carr-library/tests/storage/test_voice_backup_native_graph.py` | new | 5f07a91aca4a58a35b8848604791462ff3efdb6a |
| `carr-library/tests/test_res03_render_inventory.py` | new | a58397dcb8eb4c5a1d5362938f3283fd41141cec |
| `carr-library/tests/test_res08_read_cancellation.py` | new | fcf343b14e66f7d57d2941330803545a5d115264 |

## Історичний цикл — збереження, аудіокеш, цілісність медіа, нативна поставка і пошук

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий кандидат #251 `3ef4cdf933a96303cfb1235af7dd74322a0dbebf` (нащадок робочого HEAD, ahead 139 / behind 0). Окрема гілка `resonance/res15-stage-cache-3ef4cdf`; складений source SHA `c7a96e7ca112b8decb035a4a8779e4496aa6325d`. GitHub compare: 10 source commits, 32 paths, 0 вилучених файлів, 0 поза carr-library, ahead 10 / behind 0 від попереднього кандидата. Сім великих композицій, три незалежні контури тестування. Не прирівнювати композицiю до проходження повного тестового набору.

| PR | Frozen donor HEAD | Доказ цього циклу |
|---|---|---|
| #574 / RES-10 | `e1964e2e11599601ecb8e43eee1c2f0c89e3545f` | `8063e2a8825a2862e4cfbdbc7a635bc1f84bf526`: 2 точні hunks відтворюють donor і застосовані до складеного ingest/batches.py. O_EXCL stage ownership, захист стороннього файла та закриття fd при відмові stream adoption; попередні import fixes збережені. Source blob f627644b1fb5c9325d659fd9b0598732c60c8db2; 6 незалежних PASS, before 4 FAIL / 2 PASS, контрольована схема/публікація. |
| #575 / RES-03 | `55e19cf816e1dda07cc5aa16051d5dc523183aa2` | `db80b126312b9011f422250acf051d436fba8eed`: 3 exact hunks + 5 вузьких узгоджень audio/jobs.py; cancel before directory creation, after size/free space, hit/miss/quarantine and seal preflight, збережено strict companion inventory та receipt. Exact regression test blob 0de3403980183b262507445a3cc9b4f84ab00f08. Donor 23 PASS; незалежний повний повтор NOT_RUN. |
| #562 / RES-01 | `7c04a4f68323ef1bacbb484b285e7c4ff5c0a213` | `8c115d8684972a0307450aaa1cb6b68d691c2369`: 2 donor hunks перевірено від бази; вузьке узгодження voiceworkshop_review.py з попереднім admission. Конфліктні labels одного WAV відхиляються; NFC/trim session лише у приватній export copy. Два точні тестові файли. Donor 25 PASS не повторено; навчання/інференс NOT_RUN. |
| #557 / RES-08 | `d0b84af5e41ef0795c9b27d31160ea15a47cda13` | `b9988be9e9362dbeef6b11e2f73bf1d1f87fdbf5`: точні Ogg/MP3 extent guards і callsites після check_declared_extent; попередні FLAC RIFF RF64 AIFF, Vorbis, -xerror збережено. Source blob 7793babaff0604dd225b7ed7d720e44be77b86ac. 56 незалежних PASS: реальний FFmpeg і синтетичні fixtures; не повна черга конвертації. |
| #572 / RES-14 (supersedes #565/#542/#537/#411) | `61bf4ce812f53af5191956c1cb97343cf128a78b` | `f25c628fedd308d0baa3d2bdc5f237fc262ed1b7`, `ad1b86baa90c3887fea000a9d492b196f038c7e4`, `2f4f59c75421ea3b879087faa3295ab189a09920`: 12 змінених шляхів, 3 уже exact. Вирішено перетин build_windows_bundle.py (4 наявні hunks, збережено точний спільний helper prefix, додано відсутні функції й решту hunks); фінальний файл дорівнює donor blob 9394b394918e789013b74ce8b83e94c3a5099a93. 3 інші source файли exact donor. Wheel/lock/manifest authority, outer inventory, DLL/link re-admission, no-replace publication. Donor 179 + 4 subtests не повторено; Windows/DLL/збірка/підпис NOT_RUN. |
| #569 / RES-11 | `c5b4dcf9a9ce2abf5229051c79b8a6c92a3715e3` | `76565ef165dbca75677d934f051f0796d2e3ef63`, `cebfab08c59b4766dc6afe0a129874b3a7aa4acc`: exact donor patch reproduced; desktop_app.py і federated_search.py узгоджені з попереднім UI, 3 інші source і 2 тестові файли exact donor. Окремі topical relevance, source verification, factual support, невідоме видання, UA/EN. Ranking не змінено. Donor 44 local + 308 Windows source tests не повторено. NVDA NOT_RUN. |
| #556 / RES-11 | `05bcaf724b188a6298d219281a8f55e3215b6fdc` | `c7a96e7ca112b8decb035a4a8779e4496aa6325d`: 3 exact new paths, 15 synthetic docs, 24 UK/EN/SK queries (на мову: 3 answer, 3 topic-only, 2 off-topic). 12 незалежних PASS exact script/fixture/test. Existing evaluator blob dc7cbe846160cc7aacaf2b27c5306147e4b208c1 відрізняється від donor-tested b176d9ca32a1bba7ec2844e2d6dfca9c4213d184; full evaluation/model inference NOT_RUN. |

Independent local replay: Linux Python 3.13.5 / pytest 9.0.2 / FFmpeg 7.1.5, `cd /mnt/data/res15-stage-cache && python -m pytest -q -s -p no:cacheprovider` — 74 PASS in 4.76s, exit 0 (35 MP3, 21 Ogg, 6 stage ownership, 12 intent projection). Before: `RES15_BEFORE=1 python -m pytest -q -p no:cacheprovider test_res10_batch_stage_ownership.py` — 4 FAIL / 2 PASS exit 1. Actual POSIX file operations; controlled schema/path/publication adapters. 32 real FFmpeg MP3 profiles: 16 Xing/Info declared truncations rejected, 16 no declared extent remain UNKNOWN. Four real Opus/Vorbis mono/stereo Ogg complete-page truncated prefixes: FFmpeg -xerror exit 0 for each, extent guard rejects; real chained/multiplexed Ogg. Fragment fingerprints (length/FNV-1a32, not crypto): media 4498/0b491ee2, stage 2215/228682ce, before 1383/7b623540. Exact donor test/script/fixture Git blob hashes checked. Not full app integration, actual owner model, acoustic review or Windows. No new language qualification.

Required documents read at fresh work HEAD; #99 closed/merged; #152/#173/#199–202 open/unmerged (fresh metadata). Open PRs reached #575 during selection. GitHub connector read/write worked; direct git ls-remote exit 128 (DNS). Both required application routes, full checkout/pytest, local engines, independent listening, native Windows/UIA/MSAA/NVDA, rights/signatures/actual installer rollback NOT_RUN/OPEN. All 18 final gates remain OPEN. No final compilation/install/canonical merge, private data or paid API. Next: full source checkout + integrated test runner; remaining cross-PR deltas; local model/native/rights acceptance.

## Історичний цикл — доступність, корпус голосів, оцінка ресурсів і повнота медіа

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий кандидат `f29696d5bd2dc160f81943827e9e8186100f75cb`; новий source SHA `db13e8508d0d151cd08057a6a7623e8239a875f4`. Окрема гілка `resonance/res15-access-corpus-media-f29696d` створена від свіжого робочого HEAD. Чотири source-композиції (43 шляхи, 0 видалень, 0 поза carr-library) і один незалежний контур тестування. Для кожної композиції звірено повний recursive file inventory path/SHA/mode/type до і після GitHub commit: 0 невідповідностей, 1821 кінцевий файловий запис.

| PR | Frozen donor HEAD | Доказ цього циклу |
|---|---|---|
| #561 / RES-13 | `fce9d0f03bff368043693524cbcc488dc474823e` | 36 exact paths, спільний предок `4296d851687563ea0d155a4f1516da093b114d3d`. Донор і live #251 diverged (2 ahead, 4 behind); жоден з 36 шляхів не змінено паралельно від спільного предка. Композиція `54ef49d6a2305b9528f2ec31dd23e40c6696e830`. Включає #465/#479/#494/#516/#524/#534/#541: menu availability, catalog, legacy queue, saved queries, locale and workspace. Donor 126 isolated PASS (9+8+15+44+46+4), не повторено тут. Native Windows/NVDA NOT_RUN. |
| #550 / RES-03 | `56f30b0d970e59bbe674e848d6517cad9de8eafc` | 2 exact files + 1 exact hunk reproduced on donor base and applied to current production.py; cancellation forwarded to existing production_request, prior logic preserved. Commit `679ddc8dfb20fdde237af0ce3d9b0d5883365d99`; admission.py blob `821b046791e2d247acfce68d283be61119a7e380`; production.py blob `12dcb05a499dd3ca56b7a32627309de23ea57d0b`. Donor 28/47 PASS not independently rerun. |
| #551 / RES-01 | `af6d10779d8c1888aca7e4fff2615960e2ab437f` | 9 exact hunks reproduce donor source then compose on current voiceworkshop_review.py, preserving prior PCM checks. Exact donor test blob `6d3473ab51380171dbc0f8194514f7daa5bc259b`; composed source `e14fe9674014a7950ca60079d23c8015bdb0af28`; commit `ba56a8bfadcc9df9340caf71802f098ba628e2a3`. Strict split receipt and selected local decoder admission. Donor real PCM spawn and 56 combined PASS not independently rerun. |
| #552 / RES-08 | `e5435b7c2c6fbd708f25be3b66be474826cf0487` | 5 hunks reproduce full donor source; 1 already present, 2 exact, 2 reconciled while retaining -xerror and Vorbis preflight. Composed media_worker.py blob `0ce0e2139efff1dbb5bc588f145d2355b14392b3`, test `f6c8cb05bf0b4c6c96249dc0f53a1aa7f9c52095`. Declared RIFF/RF64/AIFF and FLAC frames check. Donor 40 PASS not independently rerun as full suite. |

Independent local replay: Linux Python 3.13.5 / pytest 9.0.2, `cd /mnt/data/res15-access-corpus-media && python -m pytest -q -p no:cacheprovider` — 20 PASS, exit 0. 1 source fragment fingerprint test (length/FNV-1a32, not cryptographic: media 3829/f2d8f090, receipt 977/aee56d52), 3 real FFmpeg WAV/RF64/AIFF complete/truncated pairs, 5 actual FLAC profiles with correct extent and incorrect declared frame count, 1 cancellation test, 10 receipt admission tests. Real files and FFmpeg subprocess; controlled runner/input options/identifier/cancellation adapters; not full production capture runner, retained-file lease, corpus worker, training, native UI or listening. New per-language qualification: none. Local path /mnt/data/res15-access-corpus-media/.

#565 requires reconciliation: 10 paths can be adopted unchanged, 3 already match, build_windows_bundle.py diverges in existing SBOM/notice/wheel validation; do not overwrite. #557/#562 may touch newly composed media/voice boundaries; review before applying. Open PR list reached #565. Git ls-remote exit 128 (DNS); full checkout/pytest, both application E2E routes, model inference, independent listening, native Windows/UIA/MSAA/NVDA, rights/signatures/actual installer rollback NOT_RUN/OPEN. Required documents retrieved; full detailed reading of long specifications incomplete. All 18 final gates remain OPEN. No final build/install/canonical merge, private data or paid API.

## Історичний цикл — замикання залежностей ASR, імпорт, переклад і чернетки доказів

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній інтеграційний кандидат `4296d851687563ea0d155a4f1516da093b114d3d`; складений source SHA `3bd6012a2dba76d1b57e2e31bf150b874104c68c`; first composition checkpoint `c16c6541eb53ca969b466ea52b526d0f4d39b2f4`. Окрема гілка `resonance/res15-qualification-closure-4296d85`. П'ять великих одиниць — чотири композиції точних Git blobs з повторним recursive tree readback і одна локальна композиція чотирьох hunks з незалежним тестом контракту. Порівняно path/blob SHA/mode/type, усі дерева нетрунковані. 1765 попередніх і 1798 кінцевих файлових записів; 45 змін (33 нові, 12 модифікованих), 0 видалень, 0 за межами carr-library, 0 невідповідностей.

| PR | Frozen donor HEAD | Доказ цього циклу |
|---|---|---|
| #548 / RES-07 | `41df8f96d10d5d9edecdeedec0aebcbfd7a1a453` | 16/16 exact нових шляхів із #471/#485/#507/#522/#531; три відсутні раніше модулі score_observation.py, verify_pcm_observation.py, score_pcm_observation.py присутні. Збережені transcription_quality.py 69662004c3b1317425f46ca862a0cc619088d4f3 і transcription_timing.py 00f5cdbff23d131ae3f94c684a8fbbb693cbfe37. SOURCE CLOSURE; імпорти Python, 126 pytest та oracle 1008 сценаріїв повідомлено донором, не повторено тут. |
| #546 / RES-10 | `4ca1895b11838241105f62792c01c54c33d2f10b` | 17/17 exact шляхів від попереднього #251; #490, OCR provenance, V5 receipts, #526/#536 worker, EPUB/office admission, catalog copy. 102 тести повідомлено донором, не повторено. |
| #529 / RES-09 | `1796ece01d9727547e3f181b12e94a5269156232` | 10/10 missing exact шляхів локального перекладу та probe; 23 інші зміни донорського дерева вже ідентичні на #251, їх не переписано. Історичні 405 перевірок донора не є новим тестуванням. |
| #553 / RES-12 | `7867ef73242c8fc1102fc90aba0588eb69de1cfa` | 2/2 exact шляхи evidence_drafts.py і regression test. Старий blob збігався з робочою базою. Донор повідомляє 13 PASS, включно з двома POSIX crash cases; повтор NOT_RUN. |

#549 / RES-02: narration_text.py має різні blobs на робочій базі (1501a228ce0db770138d926a013b7c9f316cd80b) і попередньому #251 (c258def945039dd4a1d07199d2b98256dc432c95). Чотири точні hunks відтворюють повний donor blob fdcac300595585e930f48f00dc4c8c5626afce29, далі застосовані унікально до поточного кандидата без заміни решти файла. Новий blob 9ba4c3dd48580bc840f308eedcc2fe15bc7dfe5a, exact donor test 3d70c7c1a4422cacf57d95701d9b1f9cac2ba3ef, source checkpoint 3bd6012a2dba76d1b57e2e31bf150b874104c68c. Перевірено реальний контракт write_export(require_absent=...), blob 190df3bfc5315233ff480cfe71db4af701c8247a. Сумарно 47 source paths (34 нові, 13 змінені), без видалень. Donor full 26/51 PASS не зараховувати як нові власні тести.

Власний незалежний Linux test replay: `cd /mnt/data/res15-closure-narration && sh reproduce.sh` (Python 3.13.5, pytest 9.0.2), before 13 FAIL / 3 PASS exit 1, after 16 PASS exit 0. Exact save method fragment fingerprints (FNV-1a32, not cryptographic): before 484/01549d78, after 854/358a8eca. Контрольований Draft/публікатор, справжні temp files та POSIX link/replace: invalid overwrite/callback, early Stop, require_absent forwarding, racing foreign file preserved, existing-file denial, explicit replace, Unicode JSON. Не є тестом повного production export_file.py, збереженої історії, приватного кореня, Windows або NVDA. Donor full test suite NOT_RUN. Локальні source fragments, harness, replay і SHA-256 manifest: /mnt/data/res15-closure-narration/. Відкриті PR звірено до #553; #99 merged, #152/#173/#199–202 unmerged. PR #251 reported base_sha e7a9223e54692c118bb811062fa46fc4f7d37ae7, live ref 72e6a5c066e3ed791d8d97134aefd65510379d12.

Власні докази: GitHub GET /git/trees/{ref}?recursive=1 для бази, кандидатів і донорів; перевірено exact SHA/mode/type та незмінність усіх інших шляхів. Direct git ls-remote exit 128 (DNS). Python 3.13.5 / pytest 9.0.2 available, але повний checkout і повні нові donor Python suites NOT_RUN. Власних нових isolated pytest PASS: 16. Повне E2E обох маршрутів, реальний ASR/TTS/переклад/OCR, слухова оцінка, Windows/UIA/MSAA/NVDA, мови, rights/signatures/rollback NOT_RUN/OPEN. Фінальні ворота 0/18, жодної нової мовної кваліфікації. Не було фінальної збірки, інсталяції, платного API або canonical merge.

## Історичний цикл — PCM корпусу, медіа, PDF і відновлення

База `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній кандидат `5c5029cd2775dc5997ab0ef6f0cdf57a2c03baee`; source SHA `48f90c7689ede735c2dc6f7fb7fcd1577fc1e41b`. Гілка `resonance/res15-media-pcm-import-5c5029c` створена від свіжого HEAD; попередній кандидат ahead=128, behind=0. Compare: 1 source commit, 10 paths under carr-library (4 source, 6 tests), no deleted files. 4 source-composition units + 1 independent isolated test unit.

| PR / напрям | Frozen donor HEAD | Доказ композиції |
|---|---|---|
| #530 / VoiceWorkshop | `412da20ec010592646db2039d6621b5d49b74206` | 3 exact hunks reproduced on donor base and applied uniquely on candidate; PCM final frame admission in approval and audit; resulting source blob 052b2cf068d4980d0328426778c698c0fccc89ef, test 0686a2669fab6b3d17bea28327d26a6f1c3bcd29. |
| #533 / media | `ea2452074880393a154193763cde1f868448c4ef` | 6 exact hunks, preserved directory budget and other integrated controls; WMA/AAC duration disclosure and late Stop; source 08ba7bea568f1bcaad11a45a86bb287c3e526ec0, test 9d20f354ce4aecc366700ad7c771d607de035dd3. |
| #536 / import | `4c72a8dfb620036c81d662bcf2d7ccb64476f9cf` | 3 exact hunks, bounded numeric timeout without float overflow, ordinary PDF read bound to checked descriptor/size/hash; source ef175806b30ec0f0a7d2b2a2c5cff463c11439e3, test f15dcdf87a5e96fbff01cd8edbf3ae4564b47b11. |
| #538 / recovery | `ff472d8dc18d77402003f9f273c09aa4fc5fa824` | Source base and prior candidate blobs identical (61f6c0c38cd60706bfe85cd4fd5e34f616264a8d); adopted exact donor 68bc5828cdff3d0d4fec85abc92393da37f63b1b and 3 exact new tests (36fd989a94c9aba3c8efb9bb625cf27bb36d745a, 8816c71ef15320f944c8bb12aa26bf6eb2724013, c7d7da210d8acdbff3499dd8fb5cb3bbbc8928ef). Bounds every namespace rescan and checks cancellation before lock handoff. Full media graph/native-lock tests NOT_RUN. |

Linux Python 3.13.5 / pytest 9.0.2: `cd /mnt/data/res15-media-pcm-import && python -m pytest -q -p no:cacheprovider test_fragments.py`: 47 PASS (14 PCM, 6 folder, 7 disclosure, 14 timeout admission, 6 job inventory). Actual PCM files, truncated last frames, file operations and bounded directory scans; controlled descriptor/path/lock-free adapters, no full runtime. Before: `python -m pytest -q -p no:cacheprovider test_before.py`: 6 FAIL/1 PASS, exit 1 (4 late Stop and 2 oversized integer OverflowError). Four additional truncated WAV cases satisfy the old audit payload-size predicate but are rejected by new final-frame check; not a full prior audit replay. Five after and two before diagnostic FNV-1a32 source fragment matches; no claim of cryptographic identity of copied fragments. Commands, files, logs and SHA256 manifest in /mnt/data/res15-media-pcm-import/. Six donor test files composed, their full execution NOT_RUN.

Independent integration dependency finding: #531 adds RTTM adapter/crosscheck/test, but imports score_observation.py, verify_pcm_observation.py, score_pcm_observation.py from scripts/qualification/res07; all three returned 404 on prior candidate AND frozen #531 head f5c2592a72deef7ed8d55c5b596fb94ac5d4b5cc. Do not copy isolated #531 until its prerequisite scripts are composed and tested; actual DER oracle NOT_RUN. Open PR list reached #540; #99 merged, #152/#173/#199–202 open/unmerged. #251 PR metadata base_sha e7a9223e54692c118bb811062fa46fc4f7d37ae7 differs from live branch compare base; treat actual branch HEAD as authority.

Git direct ls-remote exit 128 (DNS); full checkout/pytest, document→library→search→citation, scenario→voices→takes→scene→export→recovery, real inference, independent listening, native Windows/UIA/MSAA/NVDA, per-language qualification, rights/signatures/actual installer rollback NOT_RUN/OPEN. Required documents retrieved; full detailed reading of long documents incomplete. No new language-specific evidence, no final build/install/canonical merge, private data or paid API. All 18 final gates remain OPEN.

## Історичний цикл — EPUB chapter jobs і виміряний master loudness

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній кандидат `acd934a5df3fbe6d3cb62d58054290c265f74c3e`; новий source SHA `b0baf29fd8761c315309dbe00262469baa17cdd1`. Гілка `resonance/res15-epub-master-acd934a` створена від свіжого робочого HEAD; попередній кандидат ahead=125, behind=0 щодо цього HEAD. Compare нової композиції: ahead=2, behind=0, 12 змінених шляхів, усі carr-library, жодного видаленого файла.

| PR / напрям | Frozen donor HEAD | Доказ композиції |
|---|---|---|
| #436 / двомовний EPUB reader | `1b4fba5b7eef7bc3428245dbc567ea12b9e278c9` | `38da45ed7572e8757e6fbdd4fcb18c34ae23463a`: 6 змінених exact donor blobs, shared studio_dialog_language уже ідентичний. Перевірено збіг чотирьох змінюваних base blobs із кандидатом; нові файли відсутні на попередньому кандидаті. Повторний тест UI NOT_RUN. Нативна перевірка закриття без terminal callback залишається OPEN. |
| #459 / loudness correction | `de7c942776dca3ff3ee16a4dc826af09f8ee99af` | `b0baf29fd8761c315309dbe00262469baa17cdd1`: два перетини mastering.py/production.py узгоджено унікальними замінами, збережено додаткові cancellation guards та попередню логіку DSP; cache revision 3, reserve=cache.reserve, звіт із виміряного master. Чотири exact donor blobs, включно з master_loudness.py `49a1117b388c37a707a9c7c68096bf6c583416d8`. |

3 великі одиниці: дві source-композиції + незалежний isolated native DSP/component replay. Linux Python 3.13.5 / pytest 9.0.2: `cd /mnt/data/res15-epub-master && python -m pytest -q -s -p no:cacheprovider test_master.py` — 25 PASS (6 реальних FFmpeg trial/measurement at 24/48 kHz, targets -23/-18/-14 LUFS; 19 report/bypass/infeasible/budget/cancel checks). Actual LUFS -22.95/-17.95/-13.95, exact frame/rate/channel geometry, original unchanged. Local git hash-object master_loudness.py = 49a1117b388c37a707a9c7c68096bf6c583416d8. Controlled file lease, PCM reader, FFmpeg wrapper and effect schema are harness adapters, not full production owners. No full mastering, cache publication, native UI or listening qualification. No fresh language-specific evidence.

#99 merged; #152/#173/#199–202 unmerged. Direct git ls-remote exit 128 (DNS). Required documents retrieved; full detailed reading of long documents incomplete. Full checkout/pytest, both application E2E routes, model inference, independent listening, Windows/UIA/MSAA/NVDA, 135-language qualification, rights/signatures/actual rollback NOT_RUN/OPEN. Final gates 0/18. No final build/install/canonical merge, private data or paid API.

## Історичний цикл — authority оновлення, backup reads і погодження голосу

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній кандидат `a3e792312f42b459d6d4de6607762e707c5bea2e`; новий source SHA `097c7da4e423216f08d6e40c6bed111553117422`. Окрема гілка `resonance/res15-update-authority-a3e7923` створена від свіжого робочого HEAD, збережено ancestry попереднього кандидата. GitHub compare: 3 commits ahead, 0 behind, 15 paths, all under carr-library, no deleted files. 3 source-композиції + 2 незалежні тестові контури = 5 великих технічних одиниць.

| PR / напрям | Frozen donor HEAD | Доказ композиції |
|---|---|---|
| #420 / authority оновлення та recovery | `58b73c5f34a9ac856a3436653a94d1883a6c9f51` | `f28e6d04a2409072172f27c899f5dc3281fb506d`; 6 точних hunks + ручне узгодження _rollback, 5 точних hunks managed_installation, exact test blob b7d6df0555fe9fa0afb7485e9b7b01378c183ec7. Збережено попередню заборону відкату без однозначного stage/failed та додано зв'язування manifest SHA перед rename і terminal receipt. |
| #428 / backup reads | `0cc558eaa88f48951538255bacdd818c11ad2a5e` | `36a1a1066e24ac73868436eb0f788fdca64c4410`; 15 точних hunks (ще один уже наявний), три exact test blobs baa7194fdafa301529fdde0e6c8a2d581d058821, a9438fa6a2ac60be5cefc5fbb922a4c222a48304, f3cf247dbdbb60b054dabd4611b54a0db651a6f5. Descriptor identity, admitted reads, inventory/sidecar. Full backup suite NOT_RUN. |
| #433 / voice/agent | `422b44cdb19ae0c9c421b243a536d891bbed52d2` | `097c7da4e423216f08d6e40c6bed111553117422`; узгоджено 4 перетини в llm/production, збережено plan_for_studio, before_review, cancellation, renderer receipts і відсутність registry admission для voice-free проєкту; точні review/service/UI зміни та тести 1c263bedb31d7acb9532e93cb30469e6ba929053, b4d57309fe3821ae0fc72f3dff0df7c221d8fc06. |

Відтворено donor source на donor base перед композицією змінених файлів. Фактичні Linux тести Python 3.13.5 / pytest 9.0.2: `cd /mnt/data/res15-update-authority && sh reproduce.sh` — 50 PASS (24 voice review + 26 rollback). Before rollback: `ROLLBACK_BEFORE=1 python -m pytest -q -p no:cacheprovider test_rollback.py` — 7 FAIL, 8 PASS, 11 SKIP (нові методи відсутні), exit 1. After: 26 PASS, exit 0. Повторний загальний replay: 50 PASS. Відтворені 7 випадків — підмінений попередній manifest до rename або підмінений відновлений manifest до terminal receipt. Реальні тимчасові каталоги, SHA256, rename та fsync; контрольовані bundle adapter, journal і directory boundary. Voice tests використовують контрольовані plan/voice inventory та cancellation, не реальну VoiceRegistry/LLM/інференс. Звірено exact source blobs installation.py 33ecdbbc34ece104d6f01027d87dd3f4c32c5e2f, assistant/production.py ae3b73623438c64ae064e308726d072c8f19e7b1. FNV-1a32 діагностичні відбитки фрагментів: rollback before 1598/75738513, after 3374/e24cd17b; voice helpers 2032/0a1d137f, review method 2220/18b92ade. Не криптографічне підтвердження source fragments. Команди, synthetic tests, before/after/replay logs, SHA256 manifest: /mnt/data/res15-update-authority/.

#99 merged; #152/#173/#199–202 open, unmerged, not mergeable to their canonical targets. Прямий git ls-remote exit 128 (DNS). Повний checkout/pytest, обидва наскрізні маршрути, реальні локальні моделі, слухова оцінка, 135-language qualification, Windows/UIA/MSAA/NVDA, rights/signatures/actual installer rollback NOT_RUN. 0/18 final gates; no new language-specific qualification. No final build/install/canonical merge, private data or paid API. Наступні незалежні дії: reconcile #436/#459 і новіші; full source tests і два E2E; native/model/rights acceptance.

## Історичний цикл — EPUB, цитування, Брайль та незалежні метрики пошуку

Робочий HEAD `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній кандидат `539d305d3783a04bfbd910de43b91ffc91ac4f5b`; складений source SHA `a48e0b8ca8ae09eb218f470680d990ffb763af11`. Окрема гілка `resonance/res15-context-epub-539d305`, створена від свіжого робочого HEAD. Чотири технічні одиниці, чотири source-коміти, 12 змінених шляхів, нуль видалених файлів і змін поза carr-library. Compare від попереднього кандидата: ahead=4, behind=0. Композиції source-патчів перевірено відтворенням точного donor blob на donor base, далі застосуванням унікальних контекстів до інтегрованого source. Не прирівнювати до фінального приймання.

| Напрям / PR | Frozen donor HEAD | Source checkpoint і докази |
|---|---|---|
| EPUB, імпорт і читалка #472 | `4f59b9a449d65e0e79276c77df173917ef7f6e67` | `e7d7f109b22c097adc67f9e7fba089892529ccae`; три точні hunks, збережено попередню інтегровану реалізацію, blob 4f1fe11c4d5b39de685d0b0a57b8947880d5a954. Відхилення неканонічного XHTML/NCX змісту, збереження меж hr/wbr. Два точні тестові blobs b69249fda8017a158ebac4cd1668a4725aa29861 і b8206226178590736df0d1bfe92edde969f65594. Повний EPUB тест NOT_RUN у цьому циклі. |
| Читалка, точна цитата #476 | `a86a84ae8b2bca0f0f23e11aa12e5e98bea6ed5b` | `a8cc6fba03ffe45c5058c4c6a190ae4173b5d726`; точний контекст d185db9f86eddc98a31034422ce4e362a09e0192, точний тест a644d5e210010f488d8ad9593e3baf3569d6748c. Перед доступом до джерела перевірено позицію, режим clipboard, типи, межі, SHA та метадані; максимум 64 сторінки, генератор обмежений 65 елементами. Before 25 FAIL/10 PASS; after 35 PASS. |
| Брайлівський експорт #466 | `4f0b146e6d855bc71c23af6e061e91479f7c669d` | `f5f3a6064320d340a80491de8943f7a95b4f594b`; два точні hunks, точний blob adc3c669b2e3240e19f09ef7ed088e60059ae13a, тест 560abb47034b38b2a32fb1d44f6351b2ed11051c. Межі UTF-8 і перевірка таблиці до I/O, cancellable lock, перевірки до/після native call та до публікації. Тестова сюїта й реальний Liblouis NOT_RUN. |
| Пошук та наукове середовище #467 | `f9e33b77e66be829747fb1f592ec9d498a78a4c8` | `a48e0b8ca8ae09eb218f470680d990ffb763af11`; п'ять точних нових blobs, незалежні метрики precision/recall/MRR/nDCG, окремі негативні запити та перевірка source fidelity. Синтетична кваліфікаційна fixture uk/en/sk. Exact evaluator dc7cbe846160cc7aacaf2b27c5306147e4b208c1, metric tests 761d30527c7f81aa0cb4fd82d73f3494dc664379: 35 PASS. Інші retrieval suites, реальний MiniLM та application smoke NOT_RUN. |

Фактичний Linux replay: Python 3.13.5, pytest 9.0.2. Команда `cd /mnt/data/res15-context-epub && sh reproduce.sh`: 35 PASS context + 35 PASS retrieval metrics, exit 0. Before context: `PYTHONPATH=$PWD/before python -m pytest -q -p no:cacheprovider test_context_admission.py`: 25 FAIL/10 PASS, exit 1. Звірено git hash-object семи локальних файлів: before/after anchors однаковий точний blob 861f926e10447ba59ae07b75954ee9b27028735f, before context 5253f61f57d9fb92b361a8b1ebeae0fc96b734a6, after context/test та evaluator/test наведено вище. Context використовує контрольований authorized loader; retrieval metrics використовують контрольовані ранжовані результати й copy boundary. Не є фактичним пошуком повного застосунку чи оцінкою якості MiniLM. Локальні докази: /mnt/data/res15-context-epub/{before.log,after.log,retrieval.log,replay.log,source-verification.txt,manifest.json}.

Звірено точні контракти LibraryApp.create_workspace/add_text/search/copy, OfflineSemanticRanker.rank, verify_model_bundle, model_identity і thematic._groups; це перевірка вихідного контракту, не виконання evaluate(). PR #99 злитий до carr-library; #152/#173/#199–202 відкриті, незлиті й наразі не mergeable до їхніх canonical targets. Прямий git ls-remote exit 128 (DNS); GitHub API доступний. Нуль спостережених PR workflow runs на checkpoint f5f3a606. Усі 18 final gates OPEN (0/18); повний pytest, документ→бібліотека→пошук→цитата, сценарій→голоси→дублі→сцена→експорт→відновлення, локальні моделі, слухова оцінка, 135 мов, Windows/UIA/MSAA/NVDA, rights/signatures/rollback NOT_RUN. Жодного нового language-specific qualification; модельні й інтерфейсні заяви не змішувати. Немає фінальної збірки, інсталяції, платного API чи canonical merge. Наступне: узгодити #420/#428/#433/#436/#459 та новіші; виконати повний checkout і обидва наскрізні маршрути; нативне/model/rights приймання.

## Історичний цикл — незмінний план Studio після завершення аудіорежисера

База `72e6a5c066e3ed791d8d97134aefd65510379d12`; WER/playlist checkpoint `64989701717339c65a66190fd5ef1a6cb575d8d1`; source SHA `7394e379221141d62ea0e5a786b1b9f1cc882466`. Third large unit in this run: #449 frozen donor `4c00ed3cf8a53429e68ba89b0c518f5586edd534`. Composed only two callbacks and one import; preserved existing plan/defaults authority, service, submit_checked, stop/lifecycle and manual Studio opening. Completed JobReport is snapshotted as type-sensitive JSON; require consistent total/completed/results; re-read actual service.get contract on existing worker, reject changed job/row/status/scope or cancellation, return detached copy. Legacy missing defaults remains compatible; no render initiated. Service.get and JobReport fields inspected at exact integrated source. New helper blob 703a79fa37b4d5475c71349780830f918cbee886; UI blob 46e986abcdfd17eaaa7bda827a3b91af8de70ced; callback fingerprints before 2040/85d5f49a, after 3167/fb6cfe61. Exact donor helper test 4e8077de37cc502628edb07f8a0331adc53ec417, callback test 68e9f69462df4428d7327d23ac0982ee0f5f9803. 28 standalone helper tests PASS; 15 isolated callback tests PASS (before 10 FAIL/5 PASS). Callback harness uses AST-extracted exact functions, Future/event-loop and model/service/native controls are controlled dependencies. Not native wx execution, not persisted job filesystem/actual Studio inference. Command: Linux `cd /mnt/data/res15-wer-playlist/studio && PYTHONPATH=$PWD python -m pytest -q -p no:cacheprovider test_res06_studio_result_reopen.py tests/test_res06_studio_result_callback.py`; before/after callback files retained. Current run total 107 fresh passing checks (29 + 35 + 28 + 15), 46 reproduced before-test failures (20 + 16 + 10); no full-tree/actual voice qualification. Previous WER/playlist source blobs unchanged by #449. No new final PASS (0/18); full end-to-end paths, models, Windows/NVDA, rights/signatures/rollback NOT_RUN. Next: reconcile remaining #420/#428/#433/#436/#459 and newer candidates; full source tests and both end-to-end routes; native/model/rights gates.

## Попередній checkpoint цього запуску — WER, скасування, фіксація плейлиста

База `72e6a5c066e3ed791d8d97134aefd65510379d12`, попередній candidate `b9fbcbc8417fcd8d3c52da91432c04c7d2a55da9`, source/test SHA `258ff480b4d8b4e98b0359a52497e81fd590680a`. Compare confirms candidate descends from current working HEAD (behind=0). Two large units: #461 reconciled without removing integrated Unicode tokenization or minimum-edit WER; #460 three narrow playlist/control changes preserving existing timer rounding and selection lifecycle. Three source paths and three test paths changed; no deletions of files or root workflow edits.

| PR | Frozen donor HEAD | Verified composition |
|---|---|---|
| #461 | `732081cc9342c841c91dd0c79ade21aac4d24730` | Explicit known silence yields WER=None, counts retained; cancellation before/after tokenization, each DP row, each SequenceMatcher region, final result; existing UI forwards cancellation but still requires nonempty reference. Exact full module before da9b41fd2bd5d10f9cbc810cbd83fa072c6af86d, after 69662004c3b1317425f46ca862a0cc619088d4f3; exact new test e6e89cb39a646c6208e390c00d731feef1ba4969: 20 FAIL/9 PASS before, 29 PASS after. Donor separate test added, not independently replayed this run. |
| #460 | `b75f5b3d4b336148e8f8a5e744ef46d694ad6ef0` | Snapshot list before I/O, reject out-of-range values before float coercion; retain earlier timer rounding. Player blob 869f242eb3290aefebc1787969444d9d9ba84919; five after-method diagnostic FNV-1a fingerprints _checked_queue f23dc41f, set_playlist 283589fc, enqueue 62ad0927, set_ab_loop 17a7c5a5, set_sleep_timer 9acfaa4f. Exact donor test blob 70ec3f7a7345f46f2501d2cf7e0b723f956c4318, source-fragment replay before 16 FAIL/19 PASS, after 35 PASS. Controlled _queue_item and stop; no native playback. |

64 fresh PASS (29 full standalone module and 35 isolated player-method tests), 36 before failures; no full-tree or real model proof. Reproduction: Linux, `cd /mnt/data/res15-wer-playlist`; `PYTHONPATH=$PWD/after python -m pytest -q -p no:cacheprovider test_res15_wer_convergence.py`; `PYTHONPATH=$PWD/after RES08_PLAYER_MODULE=player python -m pytest -q -p no:cacheprovider test_player.py`. Before uses before directory. Git checkout/ls-remote exit 128 DNS; actual full integrated routes NOT_RUN. The new WER=None is a metric for explicitly known silence, not a passed ASR evaluation; no new language support qualified. All 18 final gates remain OPEN. Native Windows/NVDA, real inference, listening, rights, signed update and rollback NOT_RUN. No final build/install/canonical merge. Pending #420/#428/#433/#436/#449/#459 and newer candidates remain open for composition; no wholesale merge.

## Історичний цикл — admission, скасування, квитанції та доступні метадані

База `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній candidate `b28dd349ec0aad074707ef27e2605a4e87b1c336`; current source SHA `3c406478af0828f15f04b4e5a0b4650323272561`; окрема гілка `resonance/res15-admission-convergence-b28dd34`. Для всіх 18 рядків це спільна база і source SHA. 12 завершених source-композицій + 1 незалежний тестовий контур = 13 технічних одиниць. GitHub compare: 12 source commits ahead, 0 behind, 28 changed paths, all under carr-library; no deletions. Exact donor content and base/current context verified; no wholesale replacement of overlapping modules.

| PR | Source checkpoint | Спосіб композиції |
|---|---|---|
| #454 | `063820f99906f97fded257e6d724de9d897788d3` | Exact #452 preimages; Windows alias/explicit archive directory validation; actual Argos archives NOT_RUN |
| #442 | `eb6b4b59071939b95f05c15f8a953d8e8fd1f374` | 2 exact source hunks; preserve existing provider ledger; profile staging and credential retention |
| #421 | `9af5a28523fa33aaacd96ab374ecd2850e18290b` | 3 exact hunks; ordered batch stop and accepted export receipt, _stopping contract checked |
| #441 | `e8f42c47bf7ecfa871b192729b72536d4d286d85` | Exact method comparison except existing required plan=expected; retain typed verifier; 24 fresh isolated PASS |
| #448 | `e2b44523bfa26c99c960eff4e6fa96d6b946dcf8` | Exact run method with two new changes only; import/catch native RenderCancelled; retain #279/#441 |
| #451 | `38ea9ba9b9e2180894ec556365f127ad53ec52e4` | 8 exact hunks; UTF-8 journal, summary state, explicit retry, writer guard; retain prior timeout changes |
| #455 | `53e3b0ca73d6456985c4f525e5746d5ed73bef8f` | 5 exact hunks; PCM verification and assembly stop boundaries |
| #457 | `7278da24f675ad9eca71acbc85ac9c1dd31a374a` | 2 exact hunks; preserve control signals and committed output identity, retain UTF-8 name/typed receipts |
| #458 | `6eb2dc89ebccea7346fef89da50612a919081c64` | 4 exact hunks; renewal admission cancellation and thread lifecycle |
| #453 | `1606464ea8cfba57a0f0a7c44d1c675592ee151f` | 2 exact hunks; Studio save admission and MP3 contract; new evidence/tests only, not rerun here |
| #456 | `c8cf07eeb29a8b08b7472c74947fb613d13cd5a8` | Exact tail preimage, legacy reconstruction one retry only when studio_defaults is None; preserve #355/#385 |
| #446 | `3c406478af0828f15f04b4e5a0b4650323272561` | Exact metadata dialog/test/docs; shared translator already identical, deduplicated; native NOT_RUN |

**Fresh source-fragment replay:** Linux Python 3.13.5, pytest 9.0.2. Exact #441 test Git blob `8f182d207bb885e98be11d7169cd1d1172c94ccb`; `BookAudioService._saved_completion` before 3157 chars / FNV-1a32 8b30307e, after 3670 / 61f9f8cc; exact book_plan._check 261 / 51af10aa. FNV is a diagnostic fragment fingerprint, not a cryptographic proof. Source composed at #441 checkpoint; #448 subsequently changes only run, not _saved_completion. Real temporary journal and typed plan JSON files, actual hash in fixture; controlled broker, receipt verifier, and application imports. Before 15 FAIL / 9 PASS (exit 1), after 24 PASS (exit 0). Initial harness import error fixed by setting module __package__; excluded from product failures. Verify actual production signature `_verified_output(directory, run_key, cancelled, *, plan)` and preserve plan=expected; no real inference/export or full package qualification. Local `cd /mnt/data/res15-admission && sh reproduce.sh`. Other donor suites NOT_RUN in this cycle; do not aggregate their historical test counts. CI source SHA PR-triggered workflow runs observed: 0.

**All final acceptance remains OPEN (0/18).** Full checkout attempt `git ls-remote https://github.com/Oleksii-debug/AudioTacticalFPS.git refs/heads/resonance/cloud-handoff` exit 128 (DNS); full pytest and both document→library→search→citation and script→voices→takes→scene→export→restore NOT_RUN. Real model inference/listening, per-language qualification, Windows keyboard/UIA/MSAA/NVDA, rights/signing/rollback NOT_RUN. Source-only #454 is not actual Argos model qualification. #446 Ukrainian/English labels are code evidence, not native execution. No new qualified languages. No final build/install/canonical merge; no paid API or private data. Donor PR #99 merged to canonical; #152/#173/#199–202 open/unmerged and not mergeable to their canonical targets. Remaining review includes #420/#428/#433/#436/#449/#459–#471 and newer work; this list is non-exhaustive.

## Історичний цикл — цілісність експорту, межі Unicode, дослідницькі дані, відновлення

База `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній кандидат `b758bc0cdb1b91aefc754fbd7feb2ded70eded09`; source SHA `6163d3b941d9d5822dc3df0bcdcd6bd76feb3f5f`; окрема гілка `resonance/res15-review-export-72e6a5c`. Для всіх 18 вимог це поточний контекст; попередні докази залишаються історичними. 9 композицій і 3 відтворені тестові контури (12 одиниць). GitHub compare: 8 source-комітів ahead, 0 behind, 21 змінений шлях, усі під carr-library, нуль видалень.

| PR | Source checkpoint | Спосіб композиції |
|---|---|---|
| #445, #452 | 47eca8f5e626080d4885c32b2f243ee82e089b19 | 5 точних blobs, prior blobs збігаються з базою або шлях відсутній; bounds SQLite і read-only Argos archive evidence |
| #444 | 57b32bf9e8bd093a13d276ae0a809787c35e6ca0 | 5 hunks; звужено лише незмінений контекст одного hunk через різний docstring, збережено попередню повторну перевірку хешів і JSON |
| #439 | 5387d988e468ee07650fc8ad7e19048acb387ade | 3 точні hunks у kx47_omnivoice, без втрати попередньої перевірки рушія |
| #440 | 1f6aaa2278748525735ee5b8e97c662f2b6a5540 | 10 точних hunks, pending import bytes/cancel, 2 точні test blobs |
| #438 | 869de969df29cdeb6de1c255e3ad219334fd3407 | ручне узгодження UTF-8 byte budget і попереднього Windows device prefix; 4 додаткових регресійних випадки |
| #450 | 8145544d1281379acd8b42e172debbbb6f946e54 | 3+2 точні hunks, історична назва підтверджується саме квитанцією |
| #437 | 79e760650e1646b069c1ad6a00d20d3b382e4345 | 3 точні hunks, reader cancellation і rejected PCM cleanup |
| #443 | 6163d3b941d9d5822dc3df0bcdcd6bd76feb3f5f | 1 точний hunk, provider ledger inventory; збережено попередні перевірки перекладача |

Для автоматичних hunk-композицій перевірено відтворення donor source на базі та унікальність контекстів. Всі donor test counts залишаються історичними, їх не зараховано як свіжі.

**Свіжий локальний доказ (Linux, синтетичні матеріали):**
- `python -m pytest -q test_fragments.py`: 36 passed (6 звірень ідентичності фрагментів, 11 файлових inventory сценаріїв, 19 SQLite admission/tag сценаріїв). Точні _verify_stage_inventory, _admit_topics, _matrix_tags, _name, relative_path, file_identity; FNV-1a ідентичності перевірені. Справжні filesystem/SQLite, але спрощена тестова схема і контрольовані dependencies jobs/path. Не повний application export або search.
- `BOOK_BEFORE=1 python -m pytest -q book/test_book.py`: 13 failed, 17 passed. `python -m pytest -q book/test_book.py`: 30 passed. Точний output_name до/після (FNV-1a 062b58ff/ccafca6a), точний paths.py (68099a84), справжнє mkdir/write/read, multilingual filename byte limits, unchanged historical short names, distinct job suffixes, 4 Windows reserved-device cases. Збережено попередню prefix validation. Це не Windows native execution або повний book export. After blob 656ac39e2f73663231ac63dac90f63a3a8696c19; test blob 370b204416c3ec7096ce57cd78fff87570d7be4b.
- Загалом 66 PASS, із них 6 перевірок ідентичності фрагментів; 60 поведінкових випадків. 13 before failures відтворено й усунуто в book name. Локальні команди/докази: /mnt/data/res15-review-export/reproduce.sh, tests.log, book/before.log, book/after.log, source-verification.txt, manifest.json. #452 Argos archive script складено, але фактичні архіви/моделі НЕ перевірені цим циклом.
- Свіжий HEAD наприкінці source-композиції: та сама база. CI source SHA: 0 PR-triggered workflow runs observed. Пряме клонування GitHub знову не виконалося (DNS). Повний pytest, обидва наскрізні маршрути, реальний локальний інференс, слухова оцінка, 135 мов, Windows/UIA/MSAA/NVDA, підпис і відкат NOT_RUN. Усі 18 фінальних напрямів OPEN. Інтерфейс, TTS, клонування, вимова, OCR, ASR, переклад, пошук залишаються окремими доказовими полями.
- Серед непогоджених PR: #420/#421/#428/#433/#436/#441/#442/#446/#448/#449/#451/#453; перелік не вичерпний, інші воркери продовжують роботу. Не переносити їхні тести й не закривати PR до незалежного приймання.

## Історичний цикл — вхідна цілісність, DSP, кваліфікаційні матеріали і пошук

База `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий кандидат `49e517e85a378e7aac2ed8904ce2efd6511c3667`; source SHA `2932e8a1918d93f886face2a19e2c8e413910654`; окрема гілка `resonance/res15-qualification-convergence-72e6a5c`. Для всіх рядків 1–18 цей base/source SHA є поточним контекстом, а раніше наведені докази залишаються історичними. 18 компонентних композицій, 2 свіжі відтворені тестові контури (20 одиниць), 17 source-комітів; порівняння GitHub від попереднього кандидата: ahead 17, behind 0, 47 шляхів, усі під carr-library, нуль видалень. Не дорівнює завершенню функціонального приймання.

| PR | Source checkpoint | Спосіб композиції / новий контракт |
|---|---|---|
| #432 | c3e87c0cef6719c41e90a0e1ed4077059987898b | 4 нові точні blobs; синтетичний ASR corpus і Python boundary probes |
| #422 | 135f9b38720b047f7fe8fcd051e6a12d63591458 | 3 точні blobs, попередні source blobs збігалися з базою; catalog manifest and recovery |
| #429 | 634572ef6198dd45375716c3b83b2c357861aa71 | 2 точні blobs; перевірка фактичного staged update ZIP і build report |
| #434 | a4f5fcfae7f485050efb712a14ec96fd79d5f241 | 2 точні blobs; зв'язування delivery report/instructions і фінальне скасування |
| #425 | 79e8c633aea68ede258a4a2f93bc562b46dcbc1e | 3 точні blobs; bounded dictionary і strict spell worker protocol |
| #430 | 43a6a97808ddf7503ef604b63bbcb530564d42a9 | 5 точних blobs; Word wire і multilingual gold controls |
| #423 | 762997515a5bf804b9657dbd79d1efda7db10c45 | 2 точні контекстні hunks, тестовий blob; preserve previous conversion controls |
| #414 | db46f7ec495b1833ff1aae6a759134a01dc5f047 | 1 точний hunk, тестовий blob; chapter binding preserves plan preflight |
| #415 | 033db442e44c770d212a7c7716480a7a36458fd7 | 3 точні blobs; bounded saved query and cancellation |
| #418 | b2f05f5c7d970536f9d294168a2d42307d64601e | 2 точні blobs; model inventory and atomic seal |
| #419 | f330c0329c296ccf9309d59628c7c84dd1f6751b | 2 точні blobs; bootstrap/runtime manifest authority |
| #435 | 5481a171241c7c7ccbbf3f86371d28bb0a818fd1 | 6 hunks in 3 modules; first production hunk shortened only in unchanged context, preserving segment/stem/clip revisions. Master revision 2 and role loudness cache identity; exact donor regression blob |
| #424 + #426 | d0eab51e029e08e34937376e41d948befddc01f9 | Exact donor #426 tail (old tail equal to candidate), combined with #424 peak admission inside same verified_reader. #426 retained input and late-cancellation logic, #435 prefix preserved. Four exact regression blobs; full combined suite NOT_RUN |
| #417 | 23a408d9a9bc36c5ca839367e9dda12aa322a820 | 2 exact blobs; protected voice consent, archive bytes and envelope limits |
| #431 | b8513ff817d59f2ae615a5ea89989e98a51d065e | 3 context hunks; two contextual boundaries narrowed to preserve remote inventory validation and pre-request stop; 2 exact test blobs |
| #416 | e303ee14e7277f45abf7178d3ed85e6ada158948 | 2 exact blobs; queue dispatch/store/cursor authority |
| #427 | 2932e8a1918d93f886face2a19e2c8e413910654 | 3 exact hunks preserving OmniVoice wiring, exact test blob; registry writer transaction and reactivation |

Для hunk-композицій #423/#414/#435/#431/#427 спочатку перевірено відтворення точного donor source на базі, потім застосовано унікальні збіжні контексти до складеного файлу. Не переносити donor pytest counts на цю композицію. #424/#426 справді перетинаються у measure_peak/measure_loudness; механічне застосування одного поверх іншого могло б втратити контроль WAV admission, тому поєднані межі вручну. Остаточний ffmpeg.py blob `fdb36a28cd9ecc641a5a1aa2ccc8adacb3950a7b`.

**Свіжий локальний доказ (Linux, Python 3.13.5, pytest 9.0.2):**

- #432: `python -m pytest -q test_fixture_corpus.py` — 15 passed in 0.98s. Відтворено точні blobs `08d2f28e79d593535578ebf364670ce227a152ec` (generator) і `fbc87bd2787b9d26a9122fcf9c4286acaa3ca8e4` (tests), Git hashes перевірено. Реальний eSpeak, FFmpeg і ffprobe; 6 WAV, один MP4, SHA, тихий/шумний/нульовий сигнал, розташування двох синтетичних варіантів, AAC decode, no overwrite, missing voice, deterministic noise. Український голос відсутній у встановленому eSpeak, NOT_RUN. Це не реальний Whisper, diarization, WER/DER або людська слухова оцінка.
- #435: `python -m pytest -q -s test_loudnorm_graph.py` — 16 passed in 6.89s, 32 actual FFmpeg renders. Незалежний native graph replay відтворює параметри і структуру role/master filters, а не повні application wrappers. На 24/48 kHz, gain/mix 0.5/1.0, усі 8 before-silence peaks = 31130/32767; усі 8 after peaks = 0. 8 пар зі скінченним сигналом дали однакові PCM samples before/after, master зберіг відмінні канали; source WAV не змінено, виміряні frames/rate/channels незмінні. Це не full render, не доведення цільового LUFS для всіх сигналів і не Windows/слухова оцінка. Окремий replay script і логи збережено локально в /mnt/data/res15-qualification/.
- #430 donor evidence (не повторено): 18 позитивних natural-language queries не дали результату в strict all-concepts FTS5, попри 24/24 phrase controls. Це зафіксований gap тематичної релевантності, не доказ готовності семантики. Зберігати literal strictness і тестувати актуальний тематичний/semantic route окремо.
- Прямий git ls-remote не виконався через DNS github.com; GitHub API працює. Повний source checkout, обидва наскрізні маршрути, реальний локальний інференс, слухова оцінка, кваліфікація 135 мов, Windows/UIA/MSAA/NVDA, підпис і відкат NOT_RUN. CI source SHA: 0 PR-triggered workflow runs observed. Жоден із 18 фінальних напрямів не закрито.
- Наприкінці повторно отримано робочий HEAD: та сама база. Виявлено нові PR до #450; залишки з початкового зрізу #420/#421/#428/#433/#436 не складено тут. Важливі наступні перетини: #431/#443, #414/#421/#441/#448, #417/#427/#439, #416/#423/#450. Не закривати donor PR до повного незалежного приймання. #99 merged; #152 parallel historical; #173, #199–202 open; не підміняти актуальний код їхніми старими деревами.

## Історичний цикл — SBOM, EPUB, переклад, диспетчеризація і відновлення

- База всіх нових рядків: `72e6a5c066e3ed791d8d97134aefd65510379d12`; початковий інтегрований HEAD `4c14b958e4b90e5700d061822ba108d0c77c23d0`; поточний source SHA `d0e9812c033e7b7681c0b5aaa452977906e31c5b`; окрема гілка `resonance/res15-sbom-convergence-72e6a5c`. Результат: 7 компонентних композицій, 3 відтворені тестові контури, 2 точні контракти інвентарю (12 одиниць). Не прирівнювати до закритих вимог.
- #365, `5ed625666e3fce0ed60292633ef4f41e043148b3`: точні 3 blobs із PR, попередні blobs збігалися з його базою. Нормалізовані імена й версії lock та CycloneDX 1.5 збігаються: base 18/18, semantic 54/54, нуль дублікатів і відсутніх/зайвих компонентів, spylls не входить до базових списків. Це JS-звірення вихідних даних, не виконання Python read_lock або встановлення. Два кореневі workflow змінено лише для узгодження кількості, імен артефактів та стабільних ID тестів; опційні профілі 19/55 — декларативний контракт, не інстальований інвентар. CI, wheel, підпис і відкат NOT_RUN.
- #404/#410/#412, `8c65fb4086044ab31585d0b7fae99ff026b03f97`: 11 точних blobs, усі змінювані попередні файли збігаються з базою відповідних PR, шість нових тестових шляхів були відсутні. Атомарна ініціалізація backup, обмеження vault і recovery/cancel; обидва EPUB-маршрути з перевіркою метаданих, NUL, бюджетів та cancellation; інертний preflight Book CLI до захоплення джерела. Full-tree backup, Book CLI NOT_RUN.
- #405, `58da655814f533b050bae7236cad4b6ac5b87cc2`: замінено тільки точний старий section_results; збережено інші інтегровані функції модуля. Blob `222cfe4561ad83d43ddb5d6739460922dd123900`. Свіжий ізольований pytest точних фрагментів і оригінального тестового blob: до 25 FAIL/3 PASS, після 28 PASS. Порядок квитанцій, SHA-256, роздільники, бюджет, HTML-екранування. Залежності поза цим фрагментом контрольовані, повний retained-source route та модель NOT_RUN.
- #406, `d7b08b3e757ba105a8310a5d4c35d742e9a70e51`: 12 контекстних змін cancellation із збереженням plan_for_studio, _renderer_receipts, file_identity та відсутності примусового voice registry для сцен із готовими дублями. Blob `dc3106ef0cb98ad4344990edfd511d81108386e9`. 22 свіжих pytest на точному production.py і тестовому blob, контрольовані plan/registry/broker/renderer та частина файлових helper; реальні синтетичні WAV, I/O, SHA. Реальний renderer/FFmpeg/voice model NOT_RUN.
- #410: 19 свіжих pytest із реальним SQLite in-memory та точними фрагментами _metadata_text, _section_row, _page_shapes (FNV-1a badd52da, 59787e47, 678ad697), включно з перевіркою тотожності фрагментів. Перший запуск мав помилку teardown harness; виправлено саме harness і повторено. Повний EPUB import та native reader NOT_RUN.
- #413, `d0e9812c033e7b7681c0b5aaa452977906e31c5b`: 4 точні blobs UI навігації, smoke, регресії та приймання; спільний translator уже ідентичний, повторно використано. Нативний запуск і фактичне озвучення NVDA NOT_RUN.
- Свіжий підсумок: 69 PASS pytest (28+22+19), включно з однією перевіркою тотожності фрагментів; 2 окремих статичних контракти SBOM. Команди відтворення Linux: `cd /mnt/data/res15-sbom-cycle; python prepare.py; PYTHONPATH=before python -m pytest -q test_res09_section_receipts.py; PYTHONPATH=after python -m pytest -q test_res09_section_receipts.py`; `cd epub; python -m pytest -q test_epub_sql.py`; `cd ../dispatch; python -m pytest -q test_res06_render_dispatch_cancel.py`. Це не команди повного checkout. Прямий git ls-remote не виконався через DNS github.com; GitHub API читання/запис працює.
- Обидва наскрізні маршрути, повний pytest дерева, реальний локальний інференс, слухова оцінка, кваліфікація мов, Windows/UIA/MSAA/NVDA, підпис і відкат: NOT_RUN. Для каталогу мов зберігати окремо інтерфейс, TTS, клонування, вимову, OCR, ASR, переклад і пошук; жодне із синтетичних текстових випробувань не кваліфікує мовний рушій. Усі 18 напрямів OPEN. Нові PR до #423 виявлено; не всі ще узгоджені.

## Історичний цикл — узгодження нового базового OmniVoice (RES-15)

- База: `72e6a5c066e3ed791d8d97134aefd65510379d12`; попередній інтегрований HEAD: `662c89bcc61c78c2b17941aa283953d08c702659`. Двобатьківський source commit `873cec706452070f4082d219ccd2c8904a1609cf` зберігає обидві історії; окрема гілка `resonance/res15-omnivoice-convergence-72e6a5c`. Зіставлено 13 змінених файлів бази, з них один уже ідентичний. Шість спільних файлів — 7 точних контекстних блоків; production/runtime — ручна композиція. 15 змінених шляхів проти попереднього інтегрованого HEAD, усі в carr-library, без видалень.
- Напрям 1: чинні `OmniVoiceEngine` і `prepare_profile` замість несумісного `NamedOmniVoiceEngine` / старої схеми #239. Точний blob #402 `d3d8af1e41f15d82b61696c92705fce55a8c955d` і його регресійний файл включено. Збережені окремі API OpenVoice, власні чинні профілі, контроль реєстрації, локальний шлях toolkit за межами бібліотеки і перевірка runtime під час admission. Старий документ позначено HISTORICAL/SUPERSEDED. Реальний Vulkan-рендер японської й польської з одного українського синтетичного референсу описаний у [доказі нового базового коміту](../KX47_OMNIVOICE_STUDIO_UK.md); це історична нативна проба, не виконаний у цьому циклі тест нової композиції. Модельні права — лише зазначене особисте некомерційне використання; незалежна акустична оцінка і комерційний дозвіл OPEN.
- Напрям 2: `VoiceRegistry.segment_limit` та reader route враховують заявлену довжину (OmniVoice 400); контроль точних source offsets та наявний ліміт reader 1200 збережено. Реальний синтез у читалці, NVDA та native UI NOT_RUN.
- Напрями 3/4: у production збережено попередні stem routing, master/clip revisions, receipts і cancellation; додано індивідуальні межі фрагмента для синтезованих ролей. Нестандартний ліміт входить до ключа завершеного рендера; окремий revision для довгих синтезованих рядків консервативно не допускає повторного використання завершеного рендера зі старою геометрією. Короткі рядки/вибрані дублі та content-addressed кеш незмінних фрагментів збережені. Відтворено розрив українського наголосу/combining marks на межі запиту, виправлено без перевищення ліміту або втрати символів. Це не повний Unicode grapheme segmentation і не акустична кваліфікація.
- Свіжий локальний доказ (Python 3.13.5, pytest 9.0.2, Linux): точний `speech_segments` fragment 896 bytes FNV32 be9881ff; після виправлення fragment з import 1380 bytes FNV32 9eb44cbd. До: 10 failed, 13 passed; після: 23 passed. Тестовий blob `7cfe57dcb641987ac0406710f0402de4a440403d` збігається з локальним файлом. Full checkout: `cd carr-library && python -m pytest -q tests/audio/test_res15_segment_geometry.py tests/audio/test_kx47_omnivoice.py tests/audio/test_res01_omnivoice_final_admission.py` — NOT_RUN (DNS недоступний); фактичний ізольований replay: `RES15_SEGMENT_MODULE=speech_segments_before python -m pytest -q test_segments.py` та аналогічно `speech_segments_after`. #402 має власний попередній компонентний доказ; не додавати його тестові числа до цього запуску.
- Мовні вимоги: EN/UK UI, TTS, клонування, вимова, OCR, ASR, переклад і пошук залишаються окремими полями. У поточному циклі перевірено лише точну текстову геометрію UK/PL/JA/EN-матеріалів; немає нового доказу інференсу або якості будь-якої мови. Заявлений каталог не є кількістю кваліфікованих мов.
- Незавершено: full-tree pytest, обидва наскрізні маршрути, real GGUF/voice models, слухова перевірка, Windows/UIA/MSAA/фізична клавіатура/NVDA, права/підпис/відкат. Усі 18 фінальних напрямів залишаються OPEN. Не компілювати та не інсталювати реліз, не зливати канонічну гілку.

| № | Модуль / звичайний вхід (під carr-library/src/carr_library) | Критерій приймання | Доказ і стан | Незакрита дія |
|---|---|---|---|---|
| 1 | audio/kx47_voice_profile.py, kx47_named_voice.py, kx47_omnivoice.py; ui/voice_profiles.py | Дозволений WAV, один профіль, усі підтверджені рушієм доступні мови (мінімум дві у приймальному сценарії), редагована репліка, стійкість | #239/#278/#293: profile/reference and NPZ/language admission composed; actual GGUF and acoustic quality NOT_RUN; #307: додано каталог/ідентичність дозволеного WAV; 34 replay PASS (адаптований harness), real inference NOT_RUN #319/#330: exact original-reproduced hunks; runtime and real multilingual inference NOT_RUN. #349: activation metadata bounds/authority; source composition, runtime NOT_RUN. #363: складено керований голос, збережено #307/#349; 13 повторних ізольованих перевірок класу; реальне клонування NOT_RUN. #383: складено точний VoiceWorkshop measurement source/test; real acoustic NOT_RUN. Поточний цикл: #417 protected voice reference exchange, #427 registry transaction: SOURCE COMPOSED; actual cloning/rights NOT_RUN. Цикл admission: нового runtime доказу немає; фінальне приймання OPEN. #530: final PCM frame check at approval/audit; 14 isolated WAV tests PASS, actual clone/training NOT_RUN. #551: source composition of split receipt and exact local PCM spawn; 10 isolated receipt checks PASS; training/clone NOT_RUN. #562: duplicate labels/session export composed; real training NOT_RUN. #571/#582: retained voice measurement and strict shared PCM; SOURCE COMPOSED; inference NOT_RUN. #612: 17 donor paths composed; 168 reference geometry and 96 damaged reference cases independently PASS on merged wav_info projection; actual clone NOT_RUN. #618: exact-zero PCM rejection and retained identity composed (OmniVoice), actual voice inference/acoustic NOT_RUN. #615: 316/316 independent ZIP/NPY/NumPy checks PASS, 48 prior failures; #562 source contract reverified. Actual inference/training NOT_RUN. #665 opt-in native OmniVoice acceptance probe/docs/test composed; actual execution NOT_RUN. Новий робочий реєстр: історичні 7 tests portable OmniVoice identity та 31,33 с real GGUF Vulkan0 scene на власних SHA; source 0af2e85 поєднує v2 profile portability із перевіркою дозволу, runtime/reference identity та атомарним записом. New combined inference/listening NOT_RUN. | Actual two-language inference, allowed reference, listening, rights |
| 2 | reader/speech_normalization.py, reader/reading_state.py; ui/reading_desk.py, speech_preparation.py | Точний оригінал, вимова, SAPI/Piper, багатомовна навігація | #285: state bounds and reader transfer composed; source only; #309: точні blobs reading_state + новий тест; 45 replay PASS; 20 adapted live speech PASS; #327: inventory refresh/cancellation source composed; exact runtime NOT_RUN. #321: lifecycle/native newline guards composed; runtime NOT_RUN. #341: recovered duration and inventory cancellation; source composition, runtime NOT_RUN. #361/#375: ідентичність документа та Piper, 30 повторних ізольованих перевірок Piper; native SAPI/Piper NOT_RUN. #410: точні EPUB reader blobs, 19 ізольованих SQLite pytest; native NOT_RUN. Поточний цикл: #425 strict spell protocol/dictionary: SOURCE COMPOSED; real Spylls and NVDA NOT_RUN. Цикл admission: нового runtime доказу немає; фінальне приймання OPEN.  #436: bilingual contents reader and cancellable chapter dispatch composed; native close/callback NOT_RUN. #580/#570/#558: FIFO admission 27 POSIX PASS; stress and reading desk source composed; native NVDA NOT_RUN. #593/#606: exact assembled reading_state + writer_guard + native_file_metadata; 244/244 PASS, 88 prior failures reproduced. Real sidecar transfer and cancellation, not native reader or source citation. #658: 222/222 independent exact next_utterance projection PASS, 150 baseline FAIL; actual TTS/NVDA NOT_RUN. Новий кандидат: узгоджено дві групи застарілих test fixtures із параметрами скасування; повний reader suite нового SHA NOT_RUN. #745 finite narration state admission; 432 isolated PASS jointly with audio/broker; 7042d19 reader 45 PASS, current reader route NOT_RUN. 0af2e85: спільний segment_limit із cancellation, утримання мови на межах речення зі збереженням суворого resolve_language, окремі керування голосу. Новий combined source execution NOT_RUN; реєстр робочого HEAD містить історичні 31 native SAPI checks, не поточний NVDA. | SAPI 4/5, Piper, pronunciation, native reading and NVDA |
| 3 | audio/production.py, book_audio.py; ui/audio_studio.py, book_batch_dialog.py | Ролі, дублі, глави, таймінг, WAV/MP3, вибірковий перерендер | #279/#286: book parts and cancellation composed; complete render NOT_RUN; #303/#304: складено marker/landmark та UI publication; повний маршрут NOT_RUN; #323: book_store exact blob, 22 isolated replay PASS. #335: measured PCM archive counts and cancellation composed; runtime NOT_RUN. #345/#356: exact SRT literal payload, revision, review/prepare/journal; 28 fresh isolated checks, five current methods matched; full render NOT_RUN. #373: складено canonical receipt; виправлено три старі виклики _verified_output з обов'язковим plan=; повний маршрут/тест #373 NOT_RUN. #385/#386: збережено вихідні parser defaults і геометрію тексту; повний рендер NOT_RUN. #412: інертний Book CLI preflight складено; повний маршрут NOT_RUN. Поточний цикл: #414 chapter source identity and #435 affected cache revisions: SOURCE COMPOSED; full book/scene route NOT_RUN. Цикл admission: #421/#441/#448/#457: batch and retained completion stop, native RenderCancelled and committed export identity composed; 24 fresh isolated #441 PASS, full production NOT_RUN. #449: retained assistant→Studio admission snapshot and cancellation, 28 helper + 15 isolated callback PASS; full render and native UI NOT_RUN. #550: resource estimate cancellation callback composed; full production NOT_RUN. #575: cache cancellation composed; complete render NOT_RUN. #595: 445 isolated chapter metadata/encoding and contract PASS; #560 inventory cancellation composed; complete render NOT_RUN. #605/#609: 36 native chapter/attenuation PASS; old FFmpeg gapless 288/432 PASS, 144 FAIL, pinned Windows runtime NOT_RUN. Complete production NOT_RUN. #674 ordered book UI authority/source composed; complete book and scene render NOT_RUN. #663 exact donor + тест; 1039 повторних selected-function PASS, 336 реальних FFprobe cues. Історичний source CI 5184e83: selected take, stems/subtitles/resume та CLI exact-duration PASS з ToneEngine або паузою; реальні голоси не кваліфіковані. 7042d19 source CI subtitle 1013, audio CLI 6 PASS; production 27 PASS/3 FAIL on pre-#716. #739 donor real Studio local render 4 PASS on each Python; current route NOT_RUN. CI 46719592666 exact 496250e: production 30 PASS + audio CLI 6 PASS, 0 skip/fail; synthetic source routes. Fresh WORK_STATUS reports 31,33 s OmniVoice scene with resumed cache, exact historical 71a9407. 0af2e85: source reconciliation of effective segment limits, retained role scan, cache revision and selected takes. Combined route NOT_RUN. | Script→voices→takes→scene→export→restore on multiple long materials |
| 4 | audio/ffmpeg.py, recording.py; ui/audio_studio.py, audio_effects.py, recording_dialog.py | Фізичний запис, фейди/ефекти, кадри, LUFS/true peak, доріжки | #297: exact capture modules 18 isolated PASS; 4 real FFmpeg scenarios; physical device NOT_RUN; #305: 4 exact hunks у clip_audio; runtime on new composed source NOT_RUN; #316: clips/recording backup composed; 117 isolated excerpt checks PASS. #334: header/tap fragments matched, 14 fresh isolated PASS; physical capture NOT_RUN. #351/#358: master dry bypass, cancellation, clip admission; 31 fresh isolated checks on exact current mastering blob with controlled dependencies; clip suite NOT_RUN. #382/#384: складено narrow cancellation/immutable source lease; real DSP replay цього запуску NOT_RUN. Поточний цикл: #424/#426 shared native DSP leases, #435 finite filter: native graph 16 PASS, combined wrappers NOT_RUN. Цикл admission: #455/#453: PCM stop and Studio save/MP3 contract composed; device and full production NOT_RUN.  #459: measured terminal gain correction, cache revision 3; 25 isolated checks incl. 6 real FFmpeg trials; full master pipeline NOT_RUN. #550: Studio passes cancellation to resource estimates; physical device and render NOT_RUN. #595: real native compressed chapter encoding on synthetic PCM; full Studio route NOT_RUN. #605/#612: shared ffmpeg.py composition verified; 342 independent cross-contract PASS, selected methods with controlled boundary adapters; full DSP graph/device NOT_RUN. #500 prerequisite of #608 відновлено: 126 FAIL / 105 PASS → 231 PASS в independent receipt projection. PCM reader test compatibility: 56 native RIFF/RF64 byte checks PASS, 4 post-admission partition checks PASS; повна suite нового SHA NOT_RUN. 7042d19 consolidation 364, PCM partition 31, silent-sidechain 126 PASS; #739 real Studio donor qualified source/Flite on 3.11 and 3.12, device/native NVDA NOT_RUN. CI 46719592666 exact 496250e: production 30 PASS (shared route, not additional tests). 0af2e85 retains effect/loudness/stem cache revision. Physical capture and combined runtime NOT_RUN. | Full scene DSP, effect undo, physical microphone and listening |
| 5 | audio/music.py; ui/audio_generation.py | Локальні процедурні, MIDI й нейронні маршрути, кеш, відновлення | #289/#232: 25 isolated receipt/cancellation PASS on matching excerpts; native inference NOT_RUN; #312/#313: 11 exact hunks, asset integrity/MIDI cancellation; 21 replay PASS (excerpt), real inference NOT_RUN #340: reconciled scanner preserving cancellation; 17 fresh isolated PASS; real neural/music listening NOT_RUN. #346: executable identity/disk admission; 10 fresh isolated tests, exact current render_sound_cue excerpt; neural inference NOT_RUN. #362: складено checkpoint settings/schema identity; повторний runtime NOT_RUN. #377: повторна перевірка SHA accepted chunks before/after assembly, збережено fractional boundaries та #362; runtime NOT_RUN. Поточний цикл: #424 retained PCM measurement; #435 native graph 16 PASS, actual neural music/listening NOT_RUN. Цикл admission: нового runtime доказу немає; фінальне приймання OPEN.  #459: terminal master correction composed and isolated DSP PASS; actual music inference/listening NOT_RUN. #605: peak-safe music export and chapter recipe composed; measured attenuation component PASS, actual neural inference/listening NOT_RUN. #716 exact 10-path delta; відновлено FFmpeg 6 file option, durable music/cue publication. 7 version selector + 14 native FFmpeg 7.1.5 equivalence checks PASS; actual 6.1 and Windows 9.1 rerun NOT_RUN. Three production failures on pre-#716 source still need replay; #739 donor actual FFmpeg 6.1.1 Studio render PASS, current music suite NOT_RUN. CI 46719592666 exact 496250e: production 30 PASS, repeated music-compatible route; neural generation and combined tree NOT_RUN. | Real Windows FluidSynth/SoundFont, ACE-Step, long neural generation and rights |
| 6 | assistant/production.py, llm.py; ui/assistant_dialog.py | Типізований план, ручна згода, спільний сервіс і відновлення | #276/#294: 60 isolated tests on matching plan modules; 10 adapted loopback checks (older provider), not real LLM; #302: 10 exact hunks у трьох модулях; 80 replay PASS (mixed module identity), real LLM NOT_RUN; #326: resolved actual overlapping receipt guards; 17 isolated tests on exact composed production blob. #331: cross-boundary renderer receipts composed preserving #326 identity guards; full runtime NOT_RUN. #350/#355: bounded PCM inspection and editable effect proposal; 16 fresh checks, exact inspect branch/wav_info excerpts; effect handoff suite and real LLM NOT_RUN. #376/#385/#386: модельний label, typed parser defaults, literal guided source; strict JSON, _invoke та попередній #355 handoff збережено; #386: 23 fresh isolated planner PASS, 1 JSON case deselected; geometry→audio parser test NOT_RUN; real LLM NOT_RUN. #406: 22 isolated dispatch PASS, renderer controlled; real audio NOT_RUN. Поточний цикл: #435 shared renderer DSP graph regression only; end-to-end typed plan dispatch NOT_RUN. Цикл admission: #456: legacy defaults one retry only without explicit metadata; real LLM/Studio runtime NOT_RUN. #449: retained assistant→Studio admission snapshot and cancellation, 28 helper + 15 isolated callback PASS; full render and native UI NOT_RUN. #739 exact source composed except narrow CI reconciliation; donor two real CI jobs 966 PASS each, no skips, actual local synthetic HTTP + Flite Studio save/reopen/render; current source NOT_RUN. | Complete production service→studio→manual approval and real local LLM |
| 7 | transcription_service.py, transcription_quality.py; ui/transcription_dialog.py | Наданий Whisper, таймкоди, TXT/SRT/VTT/JSON, WER, мови/мовці | #296/#299: 19 isolated export PASS; real SRT/VTT reopen, TXT/JSON synthetic; ASR NOT_RUN; #317: CLI/assistant retained cancellation composed, 16 isolated PASS. #338: session class/error helper matched; 25 fresh isolated PASS; actual ASR/DER NOT_RUN. #344: reading-copy cancellation; source composition, runtime NOT_RUN. #364: Unicode і WER складено без втрати алгоритму #215; 46 повторних PASS на точному поточному модулі, ASR NOT_RUN. #380: strict worker JSON, typed settings і stop marker; збережено selected byte receipts #238; actual ASR NOT_RUN. Поточний цикл: #432 15 actual synthetic corpus tests; real Whisper/DER NOT_RUN. Цикл WER: #461 exact module 29 PASS; explicit silence and cancellation through DP; ASR inference/DER/NVDA NOT_RUN; OPEN. #531: historical dependency admission block; resolved at source level by #548. Real DER/ASR NOT_RUN. #548 closed source dependency gap; #555/#581 qualification scripts now present; actual inference/DER NOT_RUN. | Actual Whisper/diarization, mixed UA/EN, recovery and acoustic metrics |
| 8 | audio/player.py, media_conversion.py; ui/playback_controls.py, media_conversion.py | Навігація точними кадрами, швидкість, закладки, відеопотік | #277/#282/#292: shared MP3/Opus guard, 14 new checks incl 8 real encodes/reopens; no physical playback; #311: exact candidate blobs, 29 adapted replay PASS (source harness), native player NOT_RUN #322/#333: AAC timescale + ADTS tags + Vorbis preflight + player frame mapping/cancellation; 20 isolated PASS, 2 adapted route PASS, 22 actual CLI encode/probe/decode checks (controlled preset). Native player NOT_RUN. #343: stream duration and inspection cancellation; source composition, runtime NOT_RUN. #360: складено WinMM epoch accounting, native hardware NOT_RUN. #379: bounded seek and explicit A–B clear, збережено #322 start-before-commit; native NOT_RUN. Поточний цикл: #416 playback queue authority, #423 reviewed selection snapshot, #426 transcode source lease: SOURCE COMPOSED; native UI/driver NOT_RUN. Цикл playlist: #460 35 isolated method PASS, controlled inspection/stop; native playback NOT_RUN; OPEN. #533: duration disclosures and late folder Stop; 13 isolated checks PASS; codec playback NOT_RUN. #552: declared extent checks; 3 real complete/truncated container pairs and 5 real FLAC profile checks PASS, controlled runner; native playback/full conversion NOT_RUN. #557: 56 isolated extent checks PASS with real FFmpeg (historical); current source contract and both test blobs reverified, full player/conversion NOT_RUN. #543: media inventory cancellation SOURCE COMPOSED; device NOT_RUN. #609: independently repeated 432 MP3 geometry cases, 144 FAIL on old FFmpeg 7.1.5; Windows pinned runtime and native player NOT_RUN. Fresh WORK_STATUS reports 19 historical native FFmpeg player checks on 239b1e7; physical playback NOT_RUN; 0af2e85 preserves current player and transfers exact fresh smoke script. Combined Windows FFmpeg 9.1 gapless NOT_RUN. | Native player/device, speed/queue/bookmarks, Vorbis incompatible profiles and Windows encoder |
| 9 | assistant/translation_local.py; ui/translation_dialog.py | UA↔EN, оригінал, похідна, терміни, довга черга | #284/#295/#301: 61 isolated PASS on matching methods; export folder binding composed, model NOT_RUN #320/#332: snapshot cancellation + CLI input identity/commit boundaries; CLI full blob matched, 22 isolated PASS; model NOT_RUN. #352: dialog settlement and saved-job admission; 18 fresh isolated checks, current begin/jobs excerpts match; actual model NOT_RUN. #368/#370: picker settlement і deadline; 21 повторний PASS ізольованих методів picker; реальна модель NOT_RUN. #378: 34 fresh component PASS + 23 TCP PASS (synthetic server), точні source/models/test blobs; actual UA↔EN model NOT_RUN. #405: 25 FAIL/3 PASS → 28 PASS на точних фрагментах; model NOT_RUN. Поточний цикл: #431 exact local catalog and receipt directions composed preserving remote binding; model and full resume NOT_RUN. Цикл admission: #454: exact Argos archive alias guards; actual archive/model NOT_RUN. #597: archive-pair and response/resume boundaries composed (11 paths), actual model and full resume NOT_RUN. | Full export/store/recovery, actual UA↔EN local model and quality |
| 10 | extract/, ingest/; ui/import_center.py, ocr_options.py | Змішані PDF/OCR, формати, точність і незмінні оригінали | #281/#290: exact retained original/source/import blobs composed; real full OCR NOT_RUN; #306: exact file_pdf/test blobs, 21 isolated AST replay PASS; full import NOT_RUN; #324: EPUB locator protection composed, 28 isolated PASS; OCR quality remains open. #337: XML resource identity and aggregate budget; six matched fragments, 25 isolated PASS. #342: integral OCR limits and early PDF admission; source composition, runtime NOT_RUN. #359/#371: складено OCR staging/optional orientation і page cancellation; повторний OCR NOT_RUN. Поточний цикл: No fresh OCR/format route; #422 catalog recovery does not qualify extraction. Цикл admission: #451: journal state, retry and count authority; full import/OCR NOT_RUN.  #436: EPUB contents UI source composed, full import/reader NOT_RUN. #536: PDF descriptor/size/hash and integer timeout source composed; 14 isolated timeout checks PASS, actual PDF route NOT_RUN. #574: 6 isolated stage ownership PASS (4 before failures); full import NOT_RUN. #563/#568: monotone cursor and lookup integrity SOURCE COMPOSED; import/OCR route NOT_RUN. #603: exact strict journal/TXT source checkpoint composition (10 paths); full import/OCR NOT_RUN. #666 exact historical PDF/TXT attestation cancellation composed; complete import/OCR NOT_RUN. Історичний source CI 5184e83: PDF import, explicit synthetic review, exact copy and revoke PASS; managed OCR import 2 FAIL. Нова точна ревізія та mixed/native OCR gates відкриті. #746 OCR staging/inventory source composed; 192 local adapted ownership cases PASS (96 baseline FAIL); exact pinned model stage + 30 native synthetic OCR calls, 28 exact,2 ukr mismatches. Full OCR/import/attestation NOT_RUN. CI 46718038591 exact bf345714: OCR preset 283 + control 104 PASS, 0 skips; CI 46719592666 exact 496250e repeats same files and adds import/EPUB/PDF protection. Real distro Tesseract inventory provisioned, not pinned text accuracy. Combined 0af2e85 NOT_RUN. | Mixed PDF/OCR, source layers and exact citations on assembled tree |
| 11 | catalog/, storage/, ingest/; ui/catalog_panel.py, import_center.py | Ізольовані бібліотеки, дублікати, масштаб і відновлення | #281/#290/#291: bounded import and pending backup composed; complete library workflow NOT_RUN #337/#339: document archive and shared storage contracts composed; full library recovery NOT_RUN. No new complete catalog import/restore execution; integrated graph remains OPEN. Поточний цикл: #422 manifest validation and atomic retry composed; full production schema/import NOT_RUN. Цикл admission: #451: paused batch and explicit retry composition; full library graph NOT_RUN. #561: catalog tools and scope UI source composed, native NOT_RUN. #574: shared batch publication ownership composed. #558/#568: reading desk/scan integrity SOURCE COMPOSED; full document→library→search→citation NOT_RUN. #578/#603: catalog exchange and exact TXT checkpoint composed; full document→library→search→citation NOT_RUN. #666 historical source attestation source composed; complete import/recovery NOT_RUN. Історичний source CI 5184e83: academic reference backup/restore з незмінним оригіналом і evidence PASS; повний current-head scale/recovery NOT_RUN. 7042d19 synthetic academic/research route 15 PASS; current source scale, mixed import NOT_RUN. CI 46719592666 exact 496250e: worker11, batches20, scan11, publication34, extended36, crash18, catalog admission60, reports15 PASS; new combined source NOT_RUN. | Scale benchmark, isolation, import recovery and restoration |
| 12 | search/, semantic.py, semantic_cache.py; ui/search_panel.py, advanced_search.py | Дослівний, логічний, тематичний, семантичний і міжмовний пошук | #287/#300: cache/Unicode/scope changes composed; actual MiniLM NOT_RUN; #328: literal scope/NUL handling composed, runtime NOT_RUN. #329: bilingual advanced search controls and FEDERATED_MODES preserved; native route and model NOT_RUN. Three lexical FTS5 corpus probes on 1015 rows passed in archived harness, but topic_search.py blob differs from current candidate; current complete retrieval NOT_RUN. Поточний цикл: #415 saved search + #430 multilingual gold controls composed; donor strict positive queries 0/18, actual integrated semantic ranking NOT_RUN. Цикл admission: нового runtime доказу немає; фінальне приймання OPEN. #561: saved query labels and query manager composed, actual ranking/native NOT_RUN. #556/#569: 12 exact projection tests PASS; source vs relevance notices composed; MiniLM NOT_RUN. #578: semantic snapshot, prominence, scope, held-out search fixtures composed; actual integrated MiniLM NOT_RUN. Історичний source CI 5184e83: literal PDF/text search and exact-copy route PASS; actual MiniLM/held-out multilingual quality on current head NOT_RUN. 7042d19 synthetic academic/research route 15 PASS; current semantic held-out ranking NOT_RUN. CI 46719592666 exact 496250e: academic/research routes 4+6+5 PASS, not MiniLM or native NVDA qualification; combined source NOT_RUN. | Held-out ranking, multilingual search and assembled library path |
| 13 | research/saved_evidence.py, citations/; ui/research_actions.py, word_citations_dialog.py | Точне джерело/ревізія/сторінка, нотатки, Word/CSL/RIS/Zotero | #300: notebook scope and source anchor contract composed; complete citation path NOT_RUN; #315: dossier/anchor admission composed, runtime NOT_RUN. #329: source quotation/citation controls retained with bilingual labels; complete citation workflow NOT_RUN. #353: exact citation identity/geometry and historical attestation; 53 fresh isolated checks (27 new, 26 prior), current anchors/span_snapshot blobs match; full Word/Zotero route NOT_RUN. #366/#372: імпорт бібліографії/CSL та DOI/URL; 23 + 28 повторних компонентних PASS (контрольовані межі); Word/Zotero NOT_RUN. Поточний цикл: #430 Word wire controls and #415 saved query composed; complete source-to-citation route NOT_RUN. Цикл admission: #446: metadata dialog preserves original-library authority, source-only; source citation route NOT_RUN. #561: research menu composition, full citation route/native NOT_RUN. #569: factual support and edition disclosure composed; exact citation E2E NOT_RUN. #578: RIS and bibliography admission/source composition; full exact citation/Word/Zotero route NOT_RUN. #666 cancellation and #661 XML preflight composed; actual Word/citation E2E NOT_RUN. Історичний source CI 5184e83: exact reviewed PDF citation/copy, revocation fail-closed, bibliography/backup roundtrip PASS. Current head, Word/Zotero, physical UI remain NOT_RUN. #744 cached BibTeX depth 13/13 isolated PASS (4 baseline FAIL); 7042d19 academic/research E2E 15 PASS; full current BibTeX/CSL/Word and Zotero NOT_RUN. CI 46719592666 exact 496250e: both academic workflow files + research 15 PASS, PDF policy1056 and cancellation4 PASS; source route only. Native Word/Zotero and new combined source NOT_RUN. | Document→library→search→citation→Word/Zotero, independent exact offsets |
| 14 | providers.py, assistant/translation_local.py; ui/api_connections.py | Згода, ключі, еgress, бюджет і без подвійних витрат | #295/#288: catalog and trust changes composed; local zero reservation contract, vault/egress NOT_RUN #320/#332: translation boundaries composed; no new paid calls, actual provider vault/egress NOT_RUN. No new provider/egress/vault runtime qualification. #376/#378: local request cancellation, model label and wire admission; external spending/vault NOT_RUN. Поточний цикл: #431 local catalog resume composition; no paid API or external egress tests. Цикл admission: #442: bounded descriptor-bound profile reads and credential-preserving publication composed; actual vault/egress NOT_RUN. #591/#610: strict provider admission and local trust contracts composed, no real provider call/vault/egress executed. #739 reviewed synthetic local HTTP source, explicit CI fixture allowlist only; donor actual local CI PASS; paid/external provider calls and vault NOT_RUN. | Exact integrated provider ledger, consent, vault, no duplicate charge |
| 15 | library_backup.py, pending_backup.py, audio/backup.py, operations/; ui/save_all.py | Ctrl+S/Save All, збої, черги, відновлення без replay | #283/#291: cancellation and pending snapshot bounds composed; full restore NOT_RUN; #310: exact candidate blobs; 29 replay PASS (2 exact modules + historical excerpt); complete restore NOT_RUN; #325: budget/policy control composed, 31 isolated PASS. #339: shared helper and ChunkCache selected fragments matched; 22 fresh isolated PASS; full graph NOT_RUN. #348/#357: ZIP manifest and Save All cancellation; 31 base-patched + 26 composed-manifest checks, current _archive_manifest excerpt matches; complete graph NOT_RUN. #381: exact broker/models, composed bounded read_json with existing #218; actual full recovery NOT_RUN. #404: exact backup/vault source composition, full restore NOT_RUN. Поточний цикл: #416 queue receipt/cursor authority; complete Save All/backup graph NOT_RUN. Цикл admission: #421/#441/#448/#457/#451: retained book/queue/receipt and batch stop contracts; complete restore NOT_RUN. #538: exact bounded media snapshot admission; 6 isolated inventory checks PASS; actual full graph/native locks/restore NOT_RUN. #574/#575: ownership and cancellation composed; full restore NOT_RUN. #544/#564: backup voice/ASR admission SOURCE COMPOSED; full restore NOT_RUN. #600/#603: portable recovery graph, ZIP/ZIP64 and strict journal composed; complete crash restore NOT_RUN. #617: recording backup shared NativeLock, directory identity and nonempty lock guard; SOURCE COMPOSED. #593/#606: 24 exact reader-sidecar portable transfer scenarios PASS, not complete graph. CI root import correction + isolated -I bootstrap origin fixture: 8+4 subprocess contract PASS; 4 actual incremental crash tests require rerun. Receipt identity prerequisite 231 PASS projection. Full Save All graph NOT_RUN. #745 finite state admission 432 PASS (162 baseline FAIL); 7042d19 legacy restore20/incremental backup39 PASS, current complete restore NOT_RUN. CI 46719592666 exact 496250e: worker publication34, receipts17, crash18 PASS; fresh register reports historical 22 backup/render integrity tests (96c28ff), not combined 0af2e85 restore. | Save All, crash/ENOSPC, complete job graph and verified restore |
| 16 | ui/menu_localization.py, command_registry.py, language_matrix.py; audio/daisy.py | UA/EN, усі меню, Alt, фокус, UIA/MSAA/NVDA, DAISY/EPUB/BRF | #280/#298: bilingual publication and Studio controls composed; native NOT_RUN; #304: marker/publication bilingual UI source composition; native NOT_RUN #314/#329: shared dialog translator identical, clip and advanced search labels composed; keyboard/NVDA NOT_RUN. #354: bilingual appearance/export and consistent contrast; 32 fresh isolated checks; three current source blobs match; UIA/MSAA/NVDA NOT_RUN. #369: локалізація джерельного контексту, settlement; 20 повторних PASS з точним складеним anchors.py, controlled wx; native/NVDA NOT_RUN. #413: exact bilingual EPUB UI navigation source, native/NVDA NOT_RUN. Поточний цикл: #416 playback UI source only; native keyboard, UIA/MSAA, NVDA NOT_RUN. Цикл admission: #446: bilingual metadata editor and single settlement composed, shared helper identical; Windows/NVDA NOT_RUN. #561: 36 exact paths including nested command availability, locale, workspace and fallback; donor isolated results only, Windows/NVDA NOT_RUN. #569: UA/EN search notices composed; physical NVDA NOT_RUN. #604: per-job UI control identity, canonical Help, locale and live menu source composed; native Windows/NVDA NOT_RUN. #674 job refusal and stale scope guards composed; native Windows/NVDA NOT_RUN. #739 assistant UI source composed, Windows/NVDA NOT_RUN. Fresh register documents historical native reader/player and 21 keyboard/controller checks, system foreground test exit77 before key send; physical NVDA NOT_RUN. New combined source adds exact smoke changes and reconciles automatic voice settings; native combined NOT_RUN. | All menus, physical Alt/focus, UIA/MSAA, NVDA, DAISY/EPUB/Braille |
| 17 | security/, managed_installation.py, delivery_contract.py; ui/trust_status.py | Підпис, метадані, ключі, оновлення/відкат, SBOM і права | #288: monotonic trust anchor/key generation composed; signing and rollback NOT_RUN; #308: exact registration/_files/test blobs; 57 isolated replay PASS, Windows registry simulated #318/#336: cached metadata limits and rollback/ZIP changes composed; 22 isolated PASS (controlled adapter); actual signing/rollback NOT_RUN. #347: SBOM hash/graph/JSON admission; 30 fresh isolated checks, current validator/loader excerpts match; signed delivery NOT_RUN. #365 workflow count fix pending separate review. #367/#374: складено rollback bytes та wheel/notice admission; runtime NOT_RUN. #365 статично звірено, цілісний PR відкладено через два кореневі workflow. #365: 18/18 та 54/54 exact source inventory; workflow і тестові ID узгоджено; signing/CI NOT_RUN. Поточний цикл: #418/#419/#429/#434 exact source composition; actual signed delivery, Windows install/update/rollback NOT_RUN. Цикл admission: #442/#458: settings/credential publication and renewal thread lifecycle composed; signed update/rollback NOT_RUN. #565: 13 paths exact; native_runtime.py preserves donor admission and strengthens inventory/stamp/reseal, SOURCE CONTRACT VERIFIED. Native/signature execution NOT_RUN. #572: native/wheel/manifest admission composed; signing/native rollback NOT_RUN. #591/#610: 12 + 7 donor path deltas, strict local wheel plan and trusted snapshot/signed renewal exclusion composed. Independent signed/native delivery tests NOT_RUN. Source CI audit: 617/975 unique files reported; 15085 PASS, 373 FAIL/error, 25 SKIP on old diagnostic SHA, not full acceptance. #251 concurrent four RES-14 paths preserved by disjoint comparison; exact final signing/native rollback NOT_RUN. #745 finite persisted values and #746 owned OCR staging; CI narrow loopback permissions 7→13, source import roots preserved; native trust/signing/rollback NOT_RUN. | Exact rights/SBOM, signatures, update, native rollback and recoverability |
| 18 | language_qualification/catalog.py; ui/language_matrix.py | 135 ідентичностей; окремі декларації/виконання для кожної можливості | #235/#278/#293: catalog declaration/observation separation retained; engine identifiers ≠ acoustic coverage #314/#329: UA/EN source labels only; no new per-language acoustic, OCR, ASR, translation or search execution evidence. No new real engine language qualification; declaration and execution remain separate. Цикл не додає engine-language qualification; усі окремі категорії зберігаються. Поточний цикл: #432 English synthetic eSpeak fixtures generated, NOT a qualified TTS/ASR language; UA fixture unavailable. No new qualified language. Цикл admission: нового runtime доказу немає; фінальне приймання OPEN. #561 language matrix UI source composed; no new per-language inference or qualification. #556: synthetic UK/EN/SK fixture projection only; no new language qualification. No new qualified language: Unicode chapter titles and PCM geometry do not prove TTS, cloning, pronunciation, OCR, ASR, translation, or search language support. No new per-language qualification; 67 non-ASCII decimal alphabets and 12 Unicode labels tested only for reader serialization. #658 Unicode boundary execution is not language qualification; no new model-language acceptance. New limited native OCR CLI stage evidence only: eng 6/6, ukr 4/6, slk 6/6, mixed12/12 exact; no new final language qualification. OCR inventory retest is not language qualification; fresh register reports historical UA/EN real scene, not all 135 and not new combined acoustic evidence. UI release languages uk/en; TTS/cloning/pronunciation/OCR/ASR/translation/search separately unchanged for final qualification. | 135 canonical identities, separate per-feature/per-engine execution, no invented languages |

## Реєстр поточних робіт
GitHub API підтвердив 14 відкритих draft PR №214–227 до cloud-handoff, кожен
mergeable=true окремо відносно своєї цільової гілки. Це не доводить сумісності
композиції. Для всіх 14 отримано списки змінених файлів: 30 різних шляхів,
нуль попарних точних перетинів. Для HEAD і кожного кандидата запит
`GET /repos/Oleksii-debug/AudioTacticalFPS/actions/runs?head_sha=SHA` повернув
`total_count=0`; не називати це зеленим CI. Check-runs HEAD також 0.
PR API base_sha для №214–218 був початковим SHA передачі; №219–227 — поточним
HEAD (окремі описи вказують початковий SHA огляду).

| PR | Напрям | Точний head SHA |
|---|---|---|
| [214](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/214) | RES-08 | 8d89ae38dd6558cdb315b66ce090950ababe1ce1 |
| [215](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/215) | RES-07 | 54f3b20f9a16b498d6c6397c06f12861e2b74c9f |
| [216](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/216) | RES-02 | abc4e8c0842c4a5183adde0d4d0f61f04f388e39 |
| [217](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/217) | RES-04 | 7b8ede105265ae0e41b6384edc559e94bb25df04 |
| [218](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/218) | RES-12 | 5901c4da972157a24578aeca66b4a9dc8da2da39 |
| [219](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/219) | RES-10 | 8f5067db24c61e0649ae36efce9389bb72e41195 |
| [220](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/220) | RES-11 | e816d664227b47f9e6e257ae64976dee019c8912 |
| [221](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/221) | RES-06 | 61934595cae7b8196a072598ab064e418080ee2e |
| [222](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/222) | RES-05 | 536a0a96588fc38ec6d9ec0585287cee07eb1dc1 |
| [223](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/223) | RES-13 | 14fa9b64f5b3ca045ad584d597506ad6191047fb |
| [224](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/224) | RES-14 | ddb24ec1b64e83eaee78f82c5b5b7068049644e3 |
| [225](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/225) | RES-09 | 0bb399e29a71e3f65c4640668641ae26990ed5f8 |
| [226](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/226) | RES-01 | c0eacd059999b0a1c9414843f4b3e6720b78a1e4 |
| [227](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/227) | RES-03 | 01fa0e133067b23f520e8eb362e484b56a9f1d26 |

### Перетини з попередніми кандидатами
- #99 merged до carr-library. Не повторювати його інтеграцію.
- #152, #173, #199, #200, #201, #202 відкриті; API mergeable=false щодо їхніх
  власних цільових гілок. #199–202 не перетинаються точними шляхами з #214–227,
  але їхні Studio settings, recovery і voice bridge мають спільні контракти.
- #195/#225 перетин assistant/translation_local.py (новий PR явно узгоджує старий).
  #204/#221 семантичний перетин voice-free production; перевірити інтеграційний
  контракт, не переносити весь старий PR. #208/#220 різні файли/завдання.
- #210 перетинає #214/#215/#217/#218/#222 (player, ASR dialog, FFmpeg, state, music);
  #211 і #213 — ASR dialog #215; #212 — FFmpeg/music #217/#222.
- #173/#211/#213 мають інший контракт language qualification (evidence/backup).
  #211/#213 однаковий catalog blob 4bcab32d9b2539c64a9e7d7045a8767858fa4e7c
  також містить межу 256; #173 використовує старий однотеговий Voice.
  Не застосовувати широкі PR цілком і не замінювати поточні RunEvidence без
  явного перенесення даних. Узгодити декларації/оцінки на спільному HEAD.
  Точний перетин шляхів — ризик, не доказ конфлікту рядків.

## Мови: роздільні поля доказів
Не створювати новий список 135 мов; використовувати load_catalog і build_capability_matrix.
Поточний документ [language_qualification.md](../language_qualification.md)
пояснює джерело caea8c5a8a5698971d75a565cba9a5a9c00b411f і аудит
8081b24c7c33eff578e7896052d4221cfff8c684. 125 записів ресурсів, 10 відсутніх,
124 повні та 1 частковий mapping — інвентар, не мовне приймання.
| Можливість | Заявлено/відомий контракт | Виконаний тест цього запуску / доказ |
|---|---|---|
| Інтерфейс | UA/EN першого релізу; UI і menu/help окремо | #369 історичні 20 контрольованих UI-перевірок; #446 source composed, нативні NOT_RUN |
| TTS | Реєстр конкретного встановленого Voice.languages | #375: історичні 30 ізольованих тестів Piper; #432 actual EN eSpeak fixture, not product voice qualification; акустика NOT_RUN |
| Клонування | Один дозволений референс, мова репліки незалежна | Реальний інференс NOT_RUN |
| Вимова | phonemization/stress/tone/punctuation окремо | Реальна мовна оцінка NOT_RUN |
| OCR | Вибраний встановлений traineddata | #219 звітує фактичний eng/ukr/slk Linux OCR; не повторено; 01787d3 exact pinned helper + local Tesseract 5.5.0: eng6/6, ukr4/6, slk6/6, mixed12/12 exact normalized outputs; actual full import and per-language qualification OPEN. |
| ASR | Мови конкретного Whisper | #215/#364: історичні 46 компонентних PASS; #432: 15 свіжих тестів синтетичних EN inputs, UA fixture NOT_RUN; реальний ASR/DER NOT_RUN |
| Переклад | Явні пари обраного адаптера | #225 історичний синтетичний UA↔EN; #431/#454 source composed; реальна модель й архіви NOT_RUN |
| Пошук | lexical/semantic окремо | #430 gold controls composed, donor 18 positive queries missed in strict FTS5; реальний MiniLM і міжмовне ранжування NOT_RUN |

## Відтворені дефекти цього запуску
1. catalog.py blob 05f69a3345d9870903cbfe686ab4d614b741b1d9,
   build_capability_matrix: 256-tag guard відхиляє metadata, яку
   kx47_named_voice.py blob 0f6955f04371677adb6a08e7d1b5d480fa52c92e
   допускає до 1024 і повертає як Voice.languages. dordiai_discovery.py
   blob 950cb851039120f4b2051154dfd0a837db74eac3 допускає 512.
   Розширено тільки межу каталогу, не engine declarations чи реальне покриття.
   Ізольований Python guard: baseline 4 FAIL/7 PASS, candidate 11 PASS (exit 0).
   1025 і 4 некоректні metadata controls відхилено. Проби 257/512/646/1024
   синтетичні, не доказ реальних мов.
2. Імпорт execution observations перезаписував status/detail декларації.
   Додано declaration_status/declaration_detail, збережено display/status API,
   UI окремо виводить декларацію при execution. Ізольована модель переходу
   OldCapability→Capability: baseline 12 FAIL (відсутні поля), candidate
   12 PASS (exit 0); candidate/partial/unsupported/untested × 0/1/2 observations.
   Це не повний catalog parser і не wx native. 8 нових source-test випадків
   опубліковано; повний прогін NOT_RUN.

Команди ізольованих проб (Linux, локальні файли, вручну перенесені фрагменти):
```sh
cd /mnt/data/res15-probe
RES15_BASELINE=1 python -m pytest -q test_voice_inventory_boundary.py
python -m pytest -q test_voice_inventory_boundary.py
RES15_BASELINE=1 python -m pytest -q --tb=no test_declaration_evidence_boundary.py
python -m pytest -q test_declaration_evidence_boundary.py
```
SHA256 проб: 4d60ac9a7809a1c0e6994b7a70c4d92c31ea3c71974a8d7d99a315affeed7f78;
e370556cc78f3a7f22d1645195f993af2d7f4851fae2b4fe986366ba0ac198e9.
Повний source-test маршрут після checkout:
```sh
cd carr-library
PYTHONPATH=src python -m pytest -q tests/language_qualification
```
DNS github.com у локальному контейнері не працює. Реальний checkout,
усі source suites, «документ→бібліотека→пошук→цитата», «сценарій→голоси→дублі→сцена→
експорт→відновлення» NOT_RUN. На наступному складанні обов'язково виконати
існуючі tests/e2e, tests/research, tests/audio та новий #227 probe на точному SHA.
Windows/NVDA/фізичні пристрої/акустика/фінальна збірка/інсталяція/підпис/відкат
NOT_RUN; фінальне встановлення заборонене до приймання.

## Повторне звірення наприкінці запуску
Робочий HEAD незмінний. На повторному запиті 22 відкриті PR до cloud-handoff
(21 суміжний #214–234 та #235 цього напряму). Для нових #228–234: draft=true,
окремо mergeable=true, Actions runs exact SHA = 0. Дані нижче — нові
свідчення кандидатів, не перенесений PASS.

| PR | Напрям | Head SHA | Доказ за описом PR / незакрита дія |
|---|---|---|---|
| [228](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/228) | RES-04 | 0060fb1379ddf244d8d8801a2078b01b337c9bf7 | 441 реальна FFmpeg граф-проба, 260 тихих старих виходів, 0 нових; повний audio suite NOT_RUN |
| [229](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/229) | RES-12 | 99d713eb4dd6afb9556b4257e330bf05b6867125 | Save All receipt/observers: exact isolated module 12 PASS; Windows/native NOT_RUN |
| [230](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/230) | RES-10 | 07cb3717f8dbd519c28e7294df02a5a68b9a5c24 | 17 actual isolated DOCX cases, 16 old failures; full import/Word/native NOT_RUN |
| [231](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/231) | RES-06 | 1381d3cafb2ef4d800e2adcf2b8224db462dad46 | 30 isolated response envelope tests; real local model/Studio NOT_RUN |
| [232](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/232) | RES-05 | 4a7604f894dcf2f25dfcecbbe5ffbbd3792af8bd | 14 isolated checkpoint safety probes; exact source suite NOT_RUN |
| [233](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/233) | RES-08 | c0a56dd9b43cc17e8c0866d4d1db6cdd442012c7 | actual FFmpeg truncated input reproduced, strict decode rejects; service/native NOT_RUN |
| [234](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/234) | RES-13 | ff0833fafbd68abb67f78d0de2d52be865000a85 | 20 isolated keyboard label checks; native Windows dialog NOT_RUN |

Суміжні #214–234 мають 49 входжень шляхів у списках змін, 48 різних шляхів.
Єдиний точний попарний перетин у цій групі: #222/#232 —
`carr-library/src/carr_library/audio/music.py`. Це не конфлікт hunks.
Виконано точне текстове складання через GitHub-вміст (без Git merge):
базовий blob 8c13b4175a8ef4644e509cd48b605ff14c718db0; #222 blob
95cafd7a3aa9e87ceb7051772d75b9b6ee58afc9, 2 hunks; #232 blob
96eb68fff7252018bd1c0fcbe2467ed886073c50, 6 hunks. Кожен hunk знайдено
за єдиним повним старим контекстом і замінено новим. Окреме застосування
кожного patch точно дорівнює GitHub-вмісту відповідного кандидата.
Обидва порядки складання дають ідентичний текст (1017 рядків із фінальним
порожнім рядком, 59192 символи JS). TEXT_COMPOSITION_PASS, не runtime PASS:
повний combined music checkpoint/cancellation/render suite залишається NOT_RUN.
#228 та #227 мають семантичний зв'язок production/render identity;
#233 та #214 — медіа/відтворення; #229 та #218 — Save All/state publication;
#234 та #223 — localization; #231 та #221 — local plan/production.
Потрібні спільні регресії, а не автоматичне злиття. #235 власні 5 файлів
не мають точного перетину з 21 суміжним PR; #235 draft, GitHub REST
mergeable=true, mergeable_state=clean на початковому candidate
81c39ea8c1909f2a91cb408bb0c3b6857976b3ab.

## Інтеграційний цикл 30.11.2026 — складений кандидат
База незмінна: `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`. Знімок 32 draft PR №214–245;
застосовано їхні файлові зміни (не повні дерева старих гілок), тому збережено
11 файлів handoff-дельти там, де вони не були явно змінені PR №227.
Точний набір входів:
| PR | Head SHA |
|---|---|
| #214 | `8d89ae38dd6558cdb315b66ce090950ababe1ce1` |
| #215 | `54f3b20f9a16b498d6c6397c06f12861e2b74c9f` |
| #216 | `abc4e8c0842c4a5183adde0d4d0f61f04f388e39` |
| #217 | `7b8ede105265ae0e41b6384edc559e94bb25df04` |
| #218 | `5901c4da972157a24578aeca66b4a9dc8da2da39` |
| #219 | `8f5067db24c61e0649ae36efce9389bb72e41195` |
| #220 | `e816d664227b47f9e6e257ae64976dee019c8912` |
| #221 | `61934595cae7b8196a072598ab064e418080ee2e` |
| #222 | `536a0a96588fc38ec6d9ec0585287cee07eb1dc1` |
| #223 | `14fa9b64f5b3ca045ad584d597506ad6191047fb` |
| #224 | `ddb24ec1b64e83eaee78f82c5b5b7068049644e3` |
| #225 | `0bb399e29a71e3f65c4640668641ae26990ed5f8` |
| #226 | `c0eacd059999b0a1c9414843f4b3e6720b78a1e4` |
| #227 | `01fa0e133067b23f520e8eb362e484b56a9f1d26` |
| #228 | `0060fb1379ddf244d8d8801a2078b01b337c9bf7` |
| #229 | `99d713eb4dd6afb9556b4257e330bf05b6867125` |
| #230 | `07cb3717f8dbd519c28e7294df02a5a68b9a5c24` |
| #231 | `1381d3cafb2ef4d800e2adcf2b8224db462dad46` |
| #232 | `4a7604f894dcf2f25dfcecbbe5ffbbd3792af8bd` |
| #233 | `c0a56dd9b43cc17e8c0866d4d1db6cdd442012c7` |
| #234 | `ff0833fafbd68abb67f78d0de2d52be865000a85` |
| #235 | `566ce8719bdfc79e2b24b75070c610d7e176f43a` |
| #236 | `5da9382562b202391bd207bfc61d7469bcbe3276` |
| #237 | `301f37d9dd9741aa045bf4bf8d16fe82ddcc0637` |
| #238 | `0b50da6ab38dbb0da2e913aa467801bb9ecb97cc` |
| #239 | `10512d75edc44644e806783de64b9e7bef736554` |
| #240 | `9e85586d72904f1061f976174c3995d8031f057d` |
| #241 | `5143d84147856c566438edd022e99b60234beb36` |
| #242 | `028addeae2952dfffc33d8e99e83f2ae83568343` |
| #243 | `8ae69be2dd23d7f4d3c91cce6d0a62b941b3e2a9` |
| #244 | `8bd1814a7b219646e8f3df1f498554a66cd96b1f` |
| #245 | `0270feac496f10e182cba3b5745c7bc5ba9828f5` |
 
Два спільні файлові шляхи: audio/music.py (#222/#232/#242) і
audio/production.py (#228/#236). Для кожного окремий patch відтворив точний
GitHub blob кандидата з бази; застосування кожного hunk вимагало єдиного
повного старого контексту. Всі 6 перестановок music та 2 перестановки
production дали однаковий результат. Це TEXT_COMPOSITION_PASS, не виконання
функцій. Вхідні blob SHA:
- music: base 8c13b4175a8ef4644e509cd48b605ff14c718db0; #222 95cafd7a3aa9e87ceb7051772d75b9b6ee58afc9; #232 96eb68fff7252018bd1c0fcbe2467ed886073c50; #242 1dbdc3222e8fff803648cccca29dc8f84e7dd008; 6 permutations.
- production: base 9dd9eeddf193e4f3b558109ed0f95b773766281c; #228 792d7f70146e425d2b83ca3f0f9df913a1eee028; #236 a867019757cd869eb8dc23bd8519ff7e8b8a9d53; 2 permutations.

### Нові докази та залишки за 18 напрямами
| Напрям | Додатковий доказ з опису кандидата (не повторений у цьому циклі) | Залишок |
|---|---|---|
| 1 | #239: 24 ізольовані тести OmniVoice, інтеграція реєстру | Реальні GGUF/DLL, один голос двома мовами, права, cache/native |
| 2 | #240: 14 мовних/часових сценаріїв; #245: 18 сценаріїв наголосів | SAPI 4/5, Piper, NVDA, реальна вимова |
| 3 | #236: 21 перевірка receipt | Сценарій до експорту і відновлення на складеному SHA |
| 4 | #244: 27 isolated recording checks, 22 DSP graph probes | Фізичний пристрій, оцінка звучання |
| 5 | #242: 19 MusicGen receipt checks | Реальні ваги/ACE-Step, довга композиція, права |
| 6 | #231: 30 isolated response tests | Реальний локальний планувальник та погодження |
| 7 | #238: 23 passed/1 skipped зі штучним воркером | Реальний Whisper/діаризація/WER |
| 8 | #233: суворе декодування | Плеєр/відновлення/пристрій та всі формати в застосунку |
| 9 | #237: 20 Markdown tests | Реальний переклад і довга черга |
| 10 | #230: 17 DOCX tests | Повний різнорідний імпорт |
| 11 | Нового доказу масштабу немає | Ізоляція колекцій, реальні бібліотеки |
| 12 | Нового доказу MiniLM немає | Ваги, holdout, міжмовне ранжування |
| 13 | #241: 20 CSL metadata tests | Word/Zotero/CSL, ревізії та точна цитата |
| 14 | #225/#243: синтетичні контракти | Згода, бюджет, ключі, нульові витрати |
| 15 | #229: 12 Save All receipt tests | Повний граф відновлення, диск і збій |
| 16 | #234: 20 keyboard label tests | Windows UIA/MSAA, клавіатура, фактичний NVDA, DAISY/EPUB/BRF |
| 17 | #243: 20 trusted-file tests | Підпис, TUF, права та відкат |
| 18 | #235+#239: сумісні межі 1024 і 646 декларативних ID | Окрема кваліфікація мов кожного рушія; не 646 реально перевірених мов |

Реальний checkout знову NOT_RUN: `git ls-remote https://github.com/Oleksii-debug/AudioTacticalFPS.git refs/heads/resonance/cloud-handoff`
повернув Could not resolve host: github.com. Повний source pytest, обидва
інтеграційні маршрути, реальний інференс, Windows/NVDA, фінальна компіляція,
підпис та відкат залишаються NOT_RUN. Не переносити PASS із ізольованих
попередніх PR на складене дерево. Не зливати кандидат до спільних регресій.

### Перевірка складеного дерева й фактично виконані ізольовані регресії
Source candidate commit `3d559ee12a915c8475ecf426d0c50ad298f44d50`, tree `4743fafb6a1db8fa80a8b37559fb190ea67a5265`.
GitHub recursive tree comparison (both responses not truncated): 81 changed
file paths, 29 added, 52 modified, 0 deleted, 0 mode changes; all root entries
outside carr-library unchanged. Two composed blobs:
- music.py: e28edebc1fde13280a120c83245bcf4fa578ce0d
- production.py: 74543995564ca21e1118f03330e1814c8b90a958
PR #251 draft; API mergeable=true, mergeable_state=clean; PR workflow runs
for this exact head returned 0. No green CI verdict.

Locally on Linux Python 3.13.5, copied function excerpts from this candidate,
verified their lengths and FNV-1a fingerprints against the GitHub source
(also recorded SHA-256 of local copies). Not an exact full-package execution:
filesystem helpers/process/engine dependencies are test doubles; FFmpeg is real
in the MusicGen tests. Reused previous isolated test harnesses with candidate
functions, not their old logs. Added six isolated checkpoint/cancellation tests.
| Function or class/function excerpt | Length | FNV-1a |
|---|---:|---|
| production._verified_output | 2699 | 660e9176 |
| music._render_musicgen_chunk | 3641 | fd809462 |
| music._stage_budget | 661 | c6b01642 |
| music._wave_frames | 367 | 7073a155 |
| ffmpeg.WaveInfo + wav_info | 4462 | dfcb2807 |

Executed:
```sh
cd /mnt/data/res15-assembled/receipt
python -m pytest -q test_receipt.py
# 21 passed in 0.19s
cd /mnt/data/res15-assembled/music
python -m pytest -q test_musicgen_receipt.py test_combined_checkpoint.py
# 25 passed in 0.91s
```
46 PASS total, distinct cases. Six new checks: exact checkpoint PCM geometry,
stereo rejection, truncated checkpoint rejection, cancellation during and after
stage enumeration, byte-budget rejection. This is not a full render, recovery,
or cache regression on the actual installed application.
Local archive res15-assembled-evidence.zip SHA-256:
1c3a479652e283306eee60b44a311265760cad0c9d5ddc84b0ec4f9c0aac018e.

### Нові паралельні зміни після замороженого знімка
Live query showed 42 open PRs targeting cloud-handoff, including #251;
nine additional PRs not in the snapshot:
| PR | Head SHA | Exact path intersection with #251 |
|---|---|---|
| #246 | 0a3eaa10d119c2d9590b368d2ba326fb4b6af1bf | none |
| #247 | e6dd2afd46d526af0cf7b8dfb1f02e3bc4a6a5c4 | none |
| #248 | 5f7088880d5fdc8d80cd28991ca8d4d6b66011ae | audio/music.py |
| #249 | d4c52709ecae3765e6c408b8021b50f2ece358c9 | none |
| #250 | ff7b4250173621d69229b612d65e3493e8634d45 | none |
| #252 | 6f8bfa5249576fba464dd4f0d5b5f79d09599b68 | none |
| #253 | cf4accafd4d7fe792d5d96765773640366c09b5a | none |
| #254 | ebdc6bbc97783bd25ae6067578b49827064872ee | audio/production.py |
| #255 | a42a5dd431ef0a530179ad13c654c7c29aa751ee | none |
#239 also advanced again to b507326bf3be97d48ffe2409da4039097a207ec1;
the assembled source intentionally pins its earlier 10512d75 snapshot.
Compare this delta and the nine later PRs before the next composition.
#99 remains merged; #152/#173/#199–202 remain open to carr-library and reported
non-mergeable individually. Do not bring entire older trees into this candidate.
All final acceptance gates remain OPEN; next: compose new exact heads,
execute both end-to-end routes on a full checkout, qualify native Windows,
real models and rights. No final compile/install.


## Інтеграційний цикл 30.11.2026 — розширення до 42 компонентних PR
База `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`, попередній кандидат `050a08e7c06e6d60e799e204d002e0385f0bf057`. Повторно звірено відкриті PR: 43 до cloud-handoff разом із #251. Нові точні входи і кількість змінених шляхів у цій дельті:

| PR | Head SHA | Шляхів |
|---|---|---:|
| #239 | `b507326bf3be97d48ffe2409da4039097a207ec1` | 3 |
| #246 | `0a3eaa10d119c2d9590b368d2ba326fb4b6af1bf` | 5 |
| #247 | `e6dd2afd46d526af0cf7b8dfb1f02e3bc4a6a5c4` | 2 |
| #248 | `5f7088880d5fdc8d80cd28991ca8d4d6b66011ae` | 2 |
| #249 | `d4c52709ecae3765e6c408b8021b50f2ece358c9` | 4 |
| #250 | `ff7b4250173621d69229b612d65e3493e8634d45` | 4 |
| #252 | `6f8bfa5249576fba464dd4f0d5b5f79d09599b68` | 2 |
| #253 | `cf4accafd4d7fe792d5d96765773640366c09b5a` | 5 |
| #254 | `ebdc6bbc97783bd25ae6067578b49827064872ee` | 2 |
| #255 | `a42a5dd431ef0a530179ad13c654c7c29aa751ee` | 2 |
| #256 | `e0808683d72cdaa6f79f17a371b9be164586ec19` | 2 |

#239: три змінені шляхи від 10512d75; обидва Python blobs старого входу точно збігаються з попереднім кандидатом. Документ у попередньому кандидатові вже містив проміжний звіт reference review; нова версія його зберігає та додає re-admission. Нові PR #246–250, #252–256 мають 30 файлових змін; перетини тільки music.py і production.py зі старим складеним деревом. Між новими PR точних перетинів немає.

- #248 music.py: повний patch від бази відтворив точний PR-файл; один hunk не застосовувався через заміну старого _atomic_json на штатний atomic_json у попередній композиції. Узгоджено лише контекст вставки перед _render_procedural_chunk, збережено штатний атомарний запис. Решта hunks застосовані з єдиним повним контекстом. Новий blob `6f220eb61b807c618e6c0618ca56b1fdb94a8188`.
- #254 production.py: повний patch від бази відтворив точний PR-файл; усі hunks застосовані до попередньої композиції з єдиним повним контекстом. Blob `8de80d47d09bb72c6c6fae088a6b2404ccff30ca`.
- #99 merged; #152/#173/#199–202 open, mergeable=false щодо carr-library; не переносити цілі дерева.

### Дельта доказів по матриці
#239: 30 ізольованих перевірок reference review за звітом PR; #246: локалізація progress/error; #247: 25 ізольованих перевірок голосового інвентарю/master mix; #248: scratch ownership; #249: 19 timing/DER тестів, не ASR; #250: 23 ізольовані перевірки, 15 інтеграційних NOT_RUN; #252: 21 ізольована перевірка кешу; #253: 34 ізольовані перевірки MP3 та реальні FFmpeg проби, не штатна черга; #254: 24 ізольовані перевірки script boundaries; #255: 18 ізольованих перевірок translation receipts; #256: 19 HTML parser checks і повідомлений локальний OCR. Це докази окремих кандидатів, не результати нового складання.

Пряме git ls-remote повторно повернуло Could not resolve host: github.com (128). Повний source suite та обидва наскрізні маршрути NOT_RUN. Windows/NVDA, реальні моделі, підпис, rollback і фінальна компіляція NOT_RUN. Жоден із 18 напрямів не закритий. Оновлення лише гілки #251 з перевіркою очікуваного HEAD; main, carr-library, cloud-handoff не змінювати.


### Незалежні регресії розширеного складання

Тестований source SHA `74d6676042b428ad533da634b9459fdeb87f7269`, tree `1e62d97c726fd7c6931e353ba5ad9120cd3e5dc4`.
GitHub compare: 109 changed paths від робочого HEAD (46 added, 63 modified).
Дельта від попереднього кандидата: 34 (17 added, 17 modified), recursive
tree snapshots обох ревізій не truncated; нуль видалень, змін mode та
шляхів поза carr-library. PR #251 draft, mergeable=true, PR workflow runs=0.

Linux Python 3.13.5, FFmpeg 7.1.5. Джерельні фрагменти звірено з exact SHA
за довжиною і FNV-1a, повні файли transcription_timing.py та
test_transcription_timing.py, local_tools.py та test_res06_voice_inventory.py
— за Git blob SHA. Не повний package suite; інші залежності у відповідних
ізольованих harnesses є заглушками. Повторно виконано (не перенесено логи):

| Команда (від /mnt/data/res15-cycle2) | Фактичний результат |
|---|---|
| (cd old/receipt; python -m pytest -q test_receipt.py) | 21 PASS |
| (cd old/music; python -m pytest -q test_musicgen_receipt.py test_combined_checkpoint.py test_res15_scratch_composition.py) | 30 PASS |
| (cd script; PYTHONPATH=after python -m pytest -q test_res03_script_boundaries.py -k 'not public_edit') | 24 PASS, 7 deselected |
| (cd cache; RES12_ISOLATED=after python -m pytest -q test_res12_chunk_recovery.py) | 21 PASS |
| (cd voice; python -m pytest -q test_reference_review.py test_admission.py) | 30 PASS |
| (cd timing; PYTHONPATH=src python -m pytest -q tests/test_transcription_timing.py) | 19 PASS |
| (cd tools; PYTHONPATH=after python -m pytest -q test_res06_voice_inventory.py) | 25 PASS |

170 PASS, 5 нових ізольованих випадків у спільному music harness:
два реальні FFmpeg concat із різними сигналами (800+400 кадрів, 8000 Hz,
PCM16 mono, точні байти та штатний _wave_frames), ASCII/Unicode paths,
вкладені унікальні scratch, cleanup на помилці ASCII, скасування до запуску
через stub runner. Старі сторонні файли не змінені. Додано чотири
відповідні source-test випадки до існуючого test_music_scratch_ownership.py;
їхній повний package run NOT_RUN. Ізольований сценарій cancellation не
дубльовано у source suite, бо він уже там є.

Звірені FNV-1a: production._verified_output 660e9176,
_edit_line_directive 4f8bf0b0; music._render_musicgen_chunk fd809462,
_stage_budget c6b01642, _wave_frames 7073a155, _temporary_music_text
3a3b1bf8, _assemble_music_chunks c884778c; ffmpeg.WaveInfo+wav_info
dfcb2807; jobs.ChunkCache.get 75318ab1; OmniVoice reference/check
6d5b7eba, profile_parameters c3f5b575. Git blobs: timing
00f5cdbff23d131ae3f94c684a8fbbb693cbfe37 / test cb3ccff7e2166f3dd6dff3b53cba511d49ff0492;
local_tools 17a1922fb416fd1788faac29c8eeaeaa89b6f059 / test 2288cfd94a9cc467be08991af66d9d5e123a7e59.
Локальний архів res15-cycle2-evidence.zip SHA256
2f6b1ca9e1d83423600c6ea5fa8ad015798b57bf037077a37fd222437f27c030.

Реальні моделі, слухова оцінка, повний source pytest, обидва звичайні
маршрути, фізична клавіатура, NVDA, підпис, відкат NOT_RUN. DNS для git
не працює; Actions runs exact tested SHA = 0. Окремі моделі й дозволи
не були доступні. Документація і чотири додаткові тести не змінюють
перевірених runtime blobs. Фінальна збірка й інсталяція не виконувались.


## Інтеграційний цикл 30.11.2026 — 55 компонентних PR

Робочий HEAD `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`.
Попередній інтегрований SHA `0d6c49744a2c0997078eaf0ce17a36721ebec5cc`.
GitHub GET pulls (state=open, base=resonance/cloud-handoff, per_page=100)
повернув 56 відкритих draft PR, включно з #251. Новий складений source
SHA `a8093c73c2102db964de341720e990ea55fbc741`, tree
`b975413e83ad43db6876543443f606c2b123a75b`. Додано 13 компонентних PR
#257–269 та точну дельту #239. 14 технічних одиниць складання:

| PR | Head SHA | Файлів у дельті | Результат |
|---|---|---:|---|
| [#239](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/239) | `c301aa93a9f6b59a86e705670fd69dd9be7cd7ca` | 3 | OmniVoice delta from b507326b: exact predecessor blobs match |
| [#257](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/257) | `9d512930ea6381432ded8c3ead5d85cac505ade1` | 2 | production.py: 8 exact hunks; stem labels |
| [#258](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/258) | `42c63be0b58f23434a2982673383fd2215c6d2b6` | 2 | music.py: 1 exact hunk; cue geometry |
| [#259](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/259) | `b913d920cb97cd8e5595a2343e8ac3057e903ff7` | 4 | ASR receipt counters |
| [#260](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/260) | `21a0620ed614f77121ffb48ab1ebe7caee4152f7` | 4 | effect editing and typed models |
| [#261](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/261) | `aedc616508e5a3c8555647a569274814eb2c0d46` | 3 | player.py: 1 exact hunk; 18 isolated checks |
| [#262](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/262) | `702f4d3b6fec5407eab68bc56abb78aedd5ac6e4` | 3 | cursor/scan; 27 adapted replay checks |
| [#263](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/263) | `dfcdd467580a9da7fbc95a431a2cbfa25304d66e` | 2 | translation_structure.py: 4 exact hunks; 39 isolated checks |
| [#264](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/264) | `e38df0c678e034f8f656e9bef07f24e8647b533e` | 3 | pagination; 22 isolated checks |
| [#265](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/265) | `01ed6b945a37a25933aeee4d04c43de6fe4cb909` | 4 | operations labels; 26 isolated checks |
| [#266](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/266) | `0162d5733e980a44e5094e6bd166f05f867081e7` | 2 | budget ledger; 26 isolated checks |
| [#267](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/267) | `953160899e147a149bed7cbec101b22f2bfd3756` | 2 | narration; 23 isolated checks |
| [#268](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/268) | `4f0dafb7bb9f416aaab545e775480c8549029428` | 2 | snapshot; 10 isolated checks |
| [#269](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/269) | `9efab8503917332eb70ac2a5e94bc99c256f8496` | 4 | plan and checkpoints; 46 combined isolated checks incl 8 new |

33 непересічні шляхи нових PR застосовано точними Git blobs; 4 спільні
шляхи — повний patch від бази відтворює точний файл PR, усі hunks до
попереднього складеного файлу мають один повний контекст (14 hunks):
- production.py `ffbc91a494bb059c813085b01e7712e634194023`;
- music.py `394c862676b96737830764efe9fc819f296989d1`;
- player.py `b702bb71f57c1976d1aa806d79b1f39728fad06a`;
- translation_structure.py `e1c0379a549913da0b82b71fa841953fa4ab2b07`.

Три дельти #239 мають exact old blob match і замінені новими. Recursive
trees: not truncated; 40 змінених шляхів від попереднього кандидата
(14 added, 26 modified), 142 від cloud-handoff, нуль видалень, змін mode
і шляхів поза carr-library. TEXT_COMPOSITION_PASS не runtime PASS.
#99 merged; #152/#173/#199–202 open, mergeable=false до carr-library.
Не переносити їхні цілі дерева. CI для source SHA: PR Actions runs=0.

### Фактичні повторні та нові перевірки

Linux Python 3.13.5; виконано нові прогінні журнали, не використано старі PASS.
Від /mnt/data/res15-cycle3, окремі harnesses; повний пакет не збирався.
| Команда (в зазначеній підпапці) | Результат |
|---|---|
| 02: PYTHONPATH=after python -m pytest -q test_narration_empty_and_digest.py test_narration_text.py -k 'not save_roundtrip and not failed_or_cancelled_save' | 23 PASS, 2 deselected |
| 06: PYTHONPATH=after python -m pytest -q test_res06_plan_admission.py test_res06_checkpoint_admission.py test_res15_combined_voice_checkpoint.py | 46 PASS, з них 8 нових |
| 08: PYTHONPATH=after python -m pytest -q test_range_completion.py | 18 PASS |
| 09: PYTHONPATH=harness python -m pytest -q test_page_fences.py test_pr237.py | 39 PASS |
| 10: RES10_EXACT_INTAKE=1 python -m pytest -q test_scan_integrity.py | 27 PASS (adapted replay only) |
| 11: PYTHONPATH=after python -m pytest -q test_res11_cursor_bounds.py | 22 PASS |
| 12: PYTHONPATH=isolated RES12_MODE=after python -m pytest -q test_project_backup_publication.py | 10 PASS |
| 13: python -m pytest -q test_operations_labels.py | 26 PASS |
| 14: PYTHONPATH=run python -m pytest -q test_budget_transitions.py | 26 PASS |

237 isolated PASS across these selected cases, including 27 adapted replay
checks (RES-10), not 237 full-package tests. Earlier 38-case preliminary
RES-06 run is not added again. Exact full module Git blobs:
models.py 9d6af281124e2c7ceb84226aea12e0b8e5a10ef3,
validation.py 2c6c9925fd3832212228462bfc447bc197448bdc,
local_tools.py 17a1922fb416fd1788faac29c8eeaeaa89b6f059,
narration_text.py 5219d857bfa495a9fbc66f921e108b6bd088a701,
operations_labels.py 0b3ddd736fdc967fc8a7434b7a4e95dd22efb2c6.
Exact excerpt length/FNV-1a matched current source: translation combined
6468/a227c655, pagination 2253/b88353fe, PCM frame/bounds 685/356d2902,
play 1615/b4cdddbd, run 4353/02c09d71, player start 2020/f4c2d9c6,
BudgetLedger 5309/0d3b71dc, JobApproval 1486/4a83f227,
snapshot backup/manifest/restore 16104/85199560. Helpers and native device
are mocked where documented; RES-10 scan harness adapts imports/dependencies,
not exact full source (its entire local live_source fragment differs).
Do not count that as exact assembled import. All local source checks use
synthetic data. No full package or model runtime verdict.

15-та одиниця: нова cross-composition regression
`tests/assistant/test_res15_combined_voice_checkpoint.py`, Git blob
`9540e02ea9de77a8211d4146d5121e747f5627bf`. 8 PASS: four synthetic
language list sizes (0, 257, 646, 1024) through typed plan, explicit
admission, local_tools.execute, checkpoint validation/reopen; three invalid
registry shapes (1025, string, mapping); changed scope digest rejection.
No voice enumeration on checkpoint open, no generated audio or files,
no real registry/model. Scope byte budget preserved. The real service is
not invoked; its empty artifact inventory is represented explicitly.
A declaration count is not actual supported/acoustically qualified languages.

Local evidence archive: res15-cycle3-evidence.zip, SHA256
e638ff8e7d7617b30008ca97c0786f48f7a90c2dca7efb38b17e7893eb98a72a.
git ls-remote repeated: Could not resolve host: github.com (128).
Complete checkout, full pytest, both required end-to-end routes, real models,
native Windows/NVDA, listening, signatures, final build/install/rollback
NOT_RUN. All 18 release areas OPEN. Next: exact full-source regression,
two end-to-end routes and native/model/rights qualification. No merge to
cloud-handoff, carr-library or main. Preserve component PRs for review.


## Додатковий знімок 30.11.2026 — 61 компонентний PR

Повторне читання PR після публікації `ce71f091d02b7270f13d96eab5b57c150dab77b1`
повернуло 62 відкриті PR до cloud-handoff, включно з #251. Заморожено
додаткові шість точних входів:

| PR | Head SHA | Шляхів | Результат складання |
|---|---|---:|---|
| #270 | `fb584a71e58e88b49e330ef64d6fbc380d323ccd` | 2 | semantic admission, exact blobs |
| #271 | `e218438b6894085903b0e599877431d003b1cf2b` | 2 | transcription metadata, exact blobs |
| #272 | `18f29df933f641b564695865aa8208c6827f43cc` | 5 | PCM partition/extension, ffmpeg.py composed |
| #273 | `6842045128800f08e919df2f44287dc304814f4a` | 3 | ACE-Step receipt/duration, music.py composed |
| #274 | `1b76e3eccd9153ff491f2fbef3911a695ac74c77` | 2 | offline update stream/cancel, exact blobs |
| #275 | `d307d5c3c0dd5a3256d26775ed311f8649f0fdb1` | 2 | reader source budgets, exact blobs |

14 незалежних шляхів, два перетини. #272 ffmpeg.py: точне застосування
patch до бази відтворило PR blob, єдиний старий контекст у складанні.
Новий blob `4e2895c6c5dcee1300861083554a85a8117088be`.
#273 music.py: patch від бази відтворив PR blob, але контекст у складанні
конфліктував з #232: bare check() уже замінено на if check(): raise
InterruptedError. Узгоджено лише цей контекст, збережено обидві поведінки:
раннє припинення після скасування та нові strict receipt/PCM/duration guards.
Новий blob `ee0313e03642884ade552006115875c0c964da8f`.

Source candidate `421e06a87f63ef4796080597dfbacf5d328ab040`, tree
`d1273f27259a4f31b3e19726df3088311643fa96`. Recursive trees not truncated.
16 шляхів від ce71 (8 added, 8 modified), 157 від cloud-handoff (69 added,
88 modified), 0 deleted, 0 mode changes, 0 paths outside carr-library.
Це шість нових одиниць складання, не шість повних runtime acceptance.

### Нова спільна регресія #232/#272/#273

Фактично виконано у Linux:
```sh
cd /mnt/data/res15-cycle3/audio_combined
python -m pytest -q
# 9 passed in 0.05s
```
Два valid WAVEFORMATEXTENSIBLE cases (cbSize 22 та 24), два invalid extension
bounds, float geometry, duplicate JSON key, duration floor, дві late-cancel
перевірки, включно з пошкодженим receipt/WAV і cleanup. Синтетичні WAV
створено як реальні файли; worker, stage budget, verified_reader і conversion
є контрольованими заглушками. Це не реальний ACE-Step inference або FFmpeg
process execution. Звірено довжину/FNV-1a скопійованих фрагментів безпосередньо
з source SHA 421e06a: WaveInfo+wav_info 4479/c7e9e591,
_render_acestep_chunk 3734/a8316f63, _unique_object 222/305398d8.
Локальний архів res15-audio-composition-evidence.zip, SHA256
6d57d4f4ac0deae4db8ac1deb46416a2ac732af519b4d19aaae5dcfbbdabad31.

Усього за поточний запуск 22 технічні одиниці: 20 точних компонентних
складань (19 нових PR і одна дельта #239), два нові міжмодульні regression
suites. 246 distinct isolated PASS у двох source snapshots: 237 на першому,
9 targeted на другому; серед них 17 нових cases, 27 adapted replay.
Не переносити 237 PASS на другий SHA без повторного виконання.
Остаточний пакет, повний pytest, документ→бібліотека→пошук→цитата,
сценарій→голоси→дублі→сцена→експорт→відновлення, реальні моделі,
Windows/NVDA, підпис і відкат NOT_RUN. Усі 18 напрямів OPEN.


## Інтеграційний цикл 30.11.2026 — 87 компонентних PR

Frozen snapshot: 88 open PRs including #251 at start, 26 new component candidates
#276–301; #239 unchanged c301aa93. Base `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`, previous integrated
`dd26b67804e2468a562ee87841f2ed85d0051566`, new source `c5fdbc646ab22c09d5aeddeb83b19fab840c6879`, tree `382283962e7418f2e943d4db26225995811d73ed`.
Source composition only: 229 paths from base (107 added, 122 modified), no deletion.
All recursive trees complete; selected paths regular blobs 100644 inside carr-library;
20 disjoint component PRs copied by exact blob, 6 overlapping PRs reconciled.
The same-base textual patch was first reproduced against each original
candidate. Existing unrelated paths and prior guards were preserved.
At repeat check 98 open PRs, #302–311 appeared after snapshot and are NOT integrated
in this source. #99 merged into carr-library; #152/#173/#199–202 open,
mergeable=false on their own base; do not import their whole trees.

| PR | Frozen head SHA | Input paths |
|---|---|---:|
| [#276](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/276) | `a0477605ab64716097b088d38a683f76dd11e2b4` | 2 |
| [#277](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/277) | `cf2271b13767f1f514e74aa98a5c557485816c46` | 2 |
| [#278](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/278) | `51280c70ea7482bda44690a8eaf44ddfa99f8136` | 3 |
| [#279](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/279) | `524b1f647c6fca1b09acf5039463ed500837b4c5` | 6 |
| [#280](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/280) | `ab1e0a0a88e69fad77322d3b65e27750ec4db257` | 4 |
| [#281](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/281) | `e2e182bb5d26b6e152f4a806a467a17771617077` | 3 |
| [#282](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/282) | `80cae50636b1ca614484ec6972d5ce7b7d58adc4` | 4 |
| [#283](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/283) | `86cd2dd4b2915d2caa0bcd125704832f58883153` | 2 |
| [#284](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/284) | `e22e34f20159cbbce652532a167598399958346a` | 2 |
| [#285](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/285) | `c2d4ce57e74c0a9a9257599fd761bee543886055` | 4 |
| [#286](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/286) | `5b66ddae46976fafe2d66b55eae631b2be2155e1` | 2 |
| [#287](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/287) | `af3e96dd188f9dbe8782aee1edcf4dafb421e9c2` | 2 |
| [#288](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/288) | `320cf6c8b022465c6307965f0d9ceb74fca88a45` | 3 |
| [#289](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/289) | `22136687e523ef68055d13f50636108582e21441` | 2 |
| [#290](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/290) | `9d2056609b11e054d3f0875490a0366ab58aac63` | 5 |
| [#291](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/291) | `e9b62d0c5cd90d754bde3a5d0c06bb60f976c95d` | 2 |
| [#292](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/292) | `4633c8d26d854e71fdb143431f61840a2fa30060` | 3 |
| [#293](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/293) | `79f2e28e7a0b892c45965ba66a088cd3333a339a` | 3 |
| [#294](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/294) | `b1dc56faea48c794362496398f21ba923c2d1408` | 6 |
| [#295](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/295) | `19da3fb67046fdf30f49f9da60ae08b82d217d7e` | 2 |
| [#296](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/296) | `9fa1e6a9450e42b69040b9875418971e7e0fa74f` | 2 |
| [#297](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/297) | `2346bda2f4cc11b394adda1663c1eed6bfe4357e` | 2 |
| [#298](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/298) | `4508fb3cc5123c8f3dfc0d33321142538b273121` | 6 |
| [#299](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/299) | `2a367e48cb9c6b12243733ce1979606f6e750664` | 2 |
| [#300](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/300) | `95388bc1d1e3978a83828eaa93b7008063c77368` | 4 |
| [#301](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/301) | `cb919b8aaa62ee6b45ed5889cc6800f4e1779bc0` | 2 |

Actual overlaps and reconciliation:
- #282/#253: media_conversion.py and media_types.py preexisting validate_encoder
  conflicted with new separate Opus check. Preserve one admission method, add
  validate_opus_bitrate to it, reuse it in MediaChoice, pending conversion, preset
  save and encoding_options; AAC ID3v2 kept. Legacy saved preset parsing still
  works; invalid new/pending encoding rejected. New source blobs media_types
  73de2baef59f79bcf50b7f00bf00c63a24d3ea9f, media_worker
  20cb7fef1fdce0b62502fa4ecc1aac2743994010; media_conversion unchanged from #253
  because existing guards now call the expanded validator.
- #289/#232: FluidSynth strict output/receipt admission plus prior late
  cancellation checkpoints; adapted only the shared check() context.
  music.py 822501d6bedf56016aa8674a3461e86cd82eb6f8.
- #293/#226: profile ZIP bounds/CRC patch applied with exact context;
  kx47_voice_profile.py 8da0bfedff4604ebb345c9fdcbe3ee05f77a503b.
- #294/#269: shared models.py bounded decoded argument retained, detached
  Step.to_dict preserved; blob a7ca04dd22ed13df3776f7c5283443a36b36285d.
- #284/#295/#301: exact hunks on translation.py; combined language inventory,
  resume, cost labels and export destination; blob
  3f789fbc809e73bf4c16eb17846018f320d537e7. Full export/store NOT_RUN.

### New combined encoder regression and replay evidence

Linux Python 3.13.5, pytest 9.0.2, FFmpeg 7.1.5. All below newly executed,
synthetic materials, not inherited counts. New shared admission regression
14 PASS, including 6 negative legacy-preset reopens/rejections and 8 actual
FFmpeg encode/reopen (MP3 8/24/48 kHz, Opus mono/stereo, AAC, WAV, FLAC);
Unicode path/title, channels, rate, actual decode and unchanged original.
AAC title/artist/album roundtrip. Exact excerpts FNV-1a:
ConversionPreset 2806/2cc3caa7, encoding_options 1412/0b580d77,
integer 213/f385a7bb, text 321/4ae693d7. Actual tested source SHA above.
New source test tests/audio/test_res15_combined_encoder.py uses reviewed
resolve_ffmpeg, not arbitrary PATH; its full-package run NOT_RUN.

| Command from /mnt/data/res15-cycle4 | Fresh result |
|---|---|
| (cd media; python verify_source.py; python -m pytest -q test_res15_combined_encoder.py) | 14 PASS |
| (cd replay/res05-fluid-contract; PYTHONPATH=combined python -m pytest -q test_fluidsynth_output_contract.py) | 25 PASS |
| (cd replay/res06-guided-admission; PYTHONPATH=06/after python -m pytest -q test_res06_guided_admission.py 06/test_res06_plan_admission.py 06/test_res06_checkpoint_admission.py) | 60 PASS |
| (cd replay/res06-guided-admission; PYTHONPATH=loopback-combined python -m pytest -q test_res06_real_loopback_review.py) | 10 PASS ADAPTED ONLY |
| (cd replay/res09; PYTHONPATH=combined python -m pytest -q test_res09_catalog_and_ledger.py prior/test_res09_resume_admission.py) | 61 PASS |
| (cd replay/res07; python isolated_support.py after; python native_export_probe.py) | 19 PASS; 4 real file formats, FFprobe SRT/VTT |
| (cd replay/res04; PYTHONPATH=after python -m pytest -q test_res04_progress_stream.py; PYTHONPATH=after python native_probe.py) | 18 PASS; 4 real FFmpeg scenarios |

197 isolated/source-excerpt checks + 10 adapted HTTP replay checks = 207
distinct selected test cases on this run, not full package tests. Exact Git
blobs matched capture_process/capture_types/transcription_exports, plan
models/planner/validation/local_tools, llm and selected test modules.
Music 4130/b1e6283a (two omitted trailing newlines restored). Translation
six methods _binding, _summary, charge_report, _check_receipts, languages,
resume match length/FNV-1a (1350/60fd3d80,545/e767f8dd,719/7cc1005e,
671/a05be12c,793/9928de60,7093/61de477d). Isolated helper/GUI/service
dependencies are controlled. HTTP replay uses a prior providers.py blob
b9831bb4d2e0110ddb1bd87cf528a33fa5c3cfaa rather than current
ceb16b288f6b38e53a655354373a7e81b937c113; do not count it as current
provider ledger validation. No real LLM inference. Native capture 48000
frames at 24kHz stereo, -21.75 LUFS and -21.07 dBTP; stop 15360 frames.
Cancel and budget rejection did not publish. No physical microphone.

Local evidence res15-cycle4-evidence.zip SHA256
2c3d3fae14bf8fef5c7d9456b23723ccf6c2c5bbc1b17dabb62f025846518e90;
sh reproduce.sh and verify_replays.py included. New work: 26 component
compositions and one combined regression suite (27 technical units).
Language declaration and execution remain separate; no new real acoustic,
OCR-language, ASR-language, translation-language or search-language claim.
All 18 final acceptance rows OPEN. Full checkout still DNS error (128),
full source suite and both required end-to-end routes NOT_RUN; native
Windows/UIA/MSAA/NVDA, models/quality, signing and rollback NOT_RUN.
No final compilation or installation. Next: reconcile #302–311 and newer
frozen inputs, exact full-source integration tests and both end-to-end routes,
native model/accessibility/rights qualification. Preserve component PRs;
do not merge to cloud-handoff, carr-library or main.


## Інтеграційний цикл 30.11.2026 — 99 компонентних PR

Frozen base `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`; prior `24a089676f89927e1361650932c6ad72354d9db3`; composed source `f43f0da52e1d8e0f996750354c3aa3e6d407a73c`, tree `532ad4c3701b1be45846134ebe23c6127cf425ae`. 12 new component PRs #302–313, six disjoint and six with overlap, 32 exact patch hunks across eight file-inputs. Each hunk sequence first reproduced the original candidate file from base, then applied with one exact context to the preceding composition. #312 and #313 share music.py; #313 composed after #312. No merge to cloud-handoff, carr-library or main. Recursive tree comparisons not truncated: 38 distinct changed paths from prior (18 new, 20 modified), 261 from base (126 added, 135 modified); zero deletion, mode changes, or outside-product changes. No CI runs returned for source SHA. New #314–322 appeared during this run and are pending; #99 merged to canonical, #152/#173/#199–202 still open to canonical, not blindly imported.

| PR | Frozen SHA | Input paths | Composition |
|---|---|---:|---|
| [#302](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/302) | `e245fd27097b1fac789af2ceb78b78161a73a007` | 4 | 10 exact hunks + test |
| [#303](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/303) | `2843ccdada3e5755e52aeedf2d81fd8245426800` | 4 | exact blobs |
| [#304](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/304) | `4f650c787dad33d1f92aa56ec7c617da03d78773` | 5 | exact blobs |
| [#305](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/305) | `c09f33867d4c8fa92299ce53165a4485e571615c` | 2 | 4 exact hunks |
| [#306](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/306) | `c9b8d3258776ca0a09d2770f069aeec46d649879` | 2 | exact blobs |
| [#307](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/307) | `c95d4ed2aeb161b7b9373dcdf3b8c0d04535dcd1` | 4 | 4 exact hunks |
| [#308](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/308) | `ed50408719497ee55ce873094572ad11723d1129` | 2 | exact blobs |
| [#309](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/309) | `d2e3f1d5028ecd0d1da0c315abec4e42348ba120` | 4 | 3 exact hunks |
| [#310](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/310) | `33399ae4a6535fe8f1ea16d003f2ea7d98aed70c` | 5 | exact blobs |
| [#311](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/311) | `cd3cc09c033066e687e2ab14cb86524e138e13f0` | 3 | exact blobs |
| [#312](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/312) | `6e982b4c9b08b960d88980674d01fafaa254c684` | 2 | 7 exact hunks |
| [#313](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/313) | `f80579eb69c422c2ed2e020bfedea155a810100d` | 2 | 4 exact hunks |

### Фактичні повторні перевірки (не повний інтегрований pytest)

Linux, synthetic data, commands executed from extracted prior evidence archives in /mnt/data/res15-cycle5/replay; all newly executed, no inherited counts:

| Command / scope | PASS | Source identity caveat |
|---|---:|---|
| #307 PYTHONPATH=combined python -m pytest -q test_res01_managed_admission.py test_res01_reference_review_ui.py | 34 | exact published tests; selected source methods and simulated controls; full blobs differ |
| #311 python isolated.py after | 29 | exact published test; adapted legacy/processing modules and file helpers |
| #306 python reproduce.py after | 21 | exact file_pdf.py and test blob; AST class execution with cancellation dependency isolated |
| #310 PYTHONPATH=after python -m pytest -q test_res12_tree_history_cancel.py test_res12_legacy_bytes_cancel.py | 29 | exact backup_files/backup_legacy_state and tests; historical module excerpt |
| #308 PYTHONPATH=combined python -m pytest -q tests/security prior/test_trust_file_boundaries.py | 57 | exact windows_registration.py, _files.py, new test and trust boundary test; simulated registry |
| #309 PYTHONPATH=after python -m pytest -q test_reading_state.py test_res02_reading_state_cancel.py | 45 | exact reading_state and new test, filesystem harness |
| #309 PYTHONPATH=live/after python -m pytest -q live/test_res02_live_source_boundaries.py | 20 | exact test, excerpt live_speech (not full composed blob) |
| #312 RES05_SOURCE=combined python -m pytest -q test_res05_asset_boundaries.py | 21 | exact test, selected _render_music prior combined fragment, not entire current music.py |
| #302 PYTHONPATH=combined python -m pytest -q test_res06_review_cancellation.py prior | 80 | exact new test and local_tools.py; production/service harness blobs differ |

336 selected replay PASS, **not 336 exact full-package tests**, no new physical audio, no new model-language acceptance. #303/#304/#305/#313 regression suites NOT_RUN (their local harness archives not available in this run). Source-identity checks: exact #306 file_pdf fe75615e59b72130b22d2072ad6ccfec2816dba2; #308 registration 0bc14013a8c689534f39ede564578245f9271440 and _files 08b0c93fe3145a964837d1545dc161e0403f8c6b; #309 reading_state 31af1d0f789fb7bd561833264301465cec17553a; #310 backup_files fa2508198d9fcba91f410a909fa7f6f0cc9fcada and backup_legacy_state bccfd06e34e159c9bb683d3a500874c6aa2b9a89; #302 local_tools 1efdf07c572ee8d77ca3c99346f4e8a1959fb6e1. Other excerpts must not be presented as complete source matches. Local archive res15-cycle5-evidence.zip, SHA256 406a27675dd622c7f9577968a70740a22b1ed422d4738d3dd4ef8bb310e01826; sh replay.sh and fresh replay.log included. Direct git ls-remote still DNS failure.

All 18 final acceptance rows OPEN. Full integration suite, both required complete end-to-end routes, real models, listening, Windows/NVDA, rights/signatures/rollback NOT_RUN. No final compilation/installation. Next: reconcile #314–322 and subsequent frozen inputs; run complete source suite and both routes; native and rights qualification.


## Інтеграційний цикл 30.11.2026 — 107 компонентних PR

Frozen base `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`; preceding composition `7879b8de1b53305e41f8f1c88c9bb57ee5e72259`; source `61021fc520f775ee26c87996424cbda186c30826`, tree `72eebbfdc968a5179cef7188be2e05d60858a31c`. Eight disjoint PRs; exact blobs; comparison against preceding candidate shows 23 paths (13 modified, 10 added), no deletion. 284 paths against base. No runtime gate transferred.

| PR | Frozen SHA | Paths |
|---|---|---:|
| #315 | `5ad6d74d426de216d28c4811c5ae0d42a2518360` | 4 |
| #316 | `10c5ad8f9289c43e6c3960b3438b3d7a4b713602` | 4 |
| #317 | `dac6b4998a5f9f2f8324314106fc666e8495375a` | 3 |
| #323 | `e062b7735408a5ec6ac9cb8eac992e1f3694c287` | 3 |
| #324 | `f1cf53cbfb921cee3d7a8348e9a12fad22c132dc` | 2 |
| #325 | `7bb503bd53669d18284bfc50bfdd8d2519c9799e` | 3 |
| #327 | `5be93d03bd29eccb6e1a5d4970acd0ce0ea364f9` | 2 |
| #328 | `9599615805341113841e9b759188747960b878d5` | 2 |

Nine remaining frozen candidates have actual path overlap (not proven line conflicts): #314 studio_dialog_language.py (added independently); #318 updates.py; #319 kx47_named_voice.py; #320 translation_state.py/translation_structure.py; #321 live_reading.py; #322 media_worker.py/player.py; #326 production.py; #329 federated_search.py; #330 kx47_voice_profile.py. Do not copy entire overlapping files over prior changes. 

Fresh local replay from /mnt/data/res15-cycle6, Linux Python 3.13.5, pytest 9.0.2, sh replay.sh: #323 22 PASS, exact book_store and two published tests (controlled dependencies); #316 110+7 PASS (excerpt harness, not published test files); #317 16 PASS (exact test, excerpts); #324 28 PASS (exact test, adapted module); #325 31 PASS (exact policy_backup and test; facade adapted). Total 214 selected isolated checks, NOT full-package tests. #315/#327/#328 runtime NOT_RUN. Direct git ls-remote DNS error. All 18 final gates OPEN; full test suite, both end-to-end routes, actual models, Windows/NVDA, rights/signatures/rollback NOT_RUN. No final compilation/installation or merge to base.


### Доповнення цього циклу: #326, 108 PR

Source `7b7a009b4a0d771102877894b7f802a7bc9c5226`, tree `0c7476ee499acfd9657c5ef697035cd7500fd8fb`. #326 head `5a272a2a8fe13d41de27c9f9e2f7a7f2e1e002b6`: original patch reproduced its exact candidate from base, but failed exact context on prior composed production.py. Reconciled six unique substitutions: preserve _cancelled checks and duplicate-path and strict integer-size validation, add held file identity checksum and final identity/cancel recheck. Exact composed production blob `fed5aaa59c1a237ff9fc54dec522565a5f074b46` and published test `a77fabd8f022824956498dcbfcddaeda27d520c1` both match local git hash-object. 17/17 fresh isolated pytest PASS with controlled dependencies and exact _cancelled helper. Complete replay `sh replay.sh` now 231 PASS across six component scopes, NOT full package. 9 integrated PRs this run, 25 distinct changed source/test paths from previous cycle (14 modified and 11 added), plus matrix; 285 paths against base (137 added, 148 modified; no deletions or outside-product paths). Eight remaining overlaps #314/#318–322/#329–330. All final gates remain OPEN; no new model/language or release qualification. No merge or final compilation/installation.


## Інтеграційний цикл 30.11.2026 — 126 компонентних PR

Frozen base `e7a9223e54692c118bb811062fa46fc4f7d37ae7`; preceding published matrix `8c6170426389226946f42cb42d192d2277c81687`; assembled source `b3431e98772771992d6272dd95510b5cb28dfd49`, tree `53675a31693652e2203b2912df24359a17c72428`. Reconciled all 18 pending #314/#318–322/#329–340. Base advanced by documentation-only commit: all three current documentation blobs preserved; ADASP remains post-core. Recursive trees complete, source 318 changed paths against current base (165 added, 153 modified), 52 changed paths against previous candidate (29 added, 23 modified), no deletion, mode change or outside-product path. Separate integration branch, not merged to canonical or working base.

| PR | Frozen head SHA | Integration |
|---|---|---|
| [#314](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/314) | `4499f6dceee126c2fb20e7838c558f33c5929d15` | Clip UI, identical shared translator |
| [#318](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/318) | `a98a5e813209e428290a6e2c98f0c39529a9e538` | TUF cached metadata |
| [#319](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/319) | `39c2ff8a20f08b6229825a6a6ca6bcf821f1cead` | OpenVoice reference/carrier publication |
| [#320](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/320) | `122b981bea0a60bc574df9c09749633a1db2690e` | Translation snapshots/lineage |
| [#321](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/321) | `aa1f06bdd154be0aa7713d997f885dd1c620b634` | Reader lifecycle |
| [#322](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/322) | `5e8698c81ccf7ba2923ae3d7810104755473accd` | AAC/ADTS/Vorbis, player frame mapping |
| [#329](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/329) | `b5d8b7355c5a7dbde8f49b7e0955be1fd774988b` | Bilingual advanced search |
| [#330](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/330) | `0b42559b95e7d675df30d96daf3bfbf9669d6fc0` | Voice reference/model identity |
| [#331](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/331) | `75d345fa0658747ee0dad011dd19c3132b1a6608` | Cross-boundary renderer receipts |
| [#332](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/332) | `7da63fd158e69b3b00a3fe1e1bca297fc5dc7569` | Translation CLI |
| [#333](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/333) | `8d6b42ec1dacfb20d1de21fb4c9597acc2494631` | Vorbis preflight |
| [#334](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/334) | `5195af308c4e9fe9e2a85539c349b17dccd8395b` | Recording monitor |
| [#335](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/335) | `14a9acb1fed482aadf38b2c6f939b8efbd95214c` | Measured PCM ZIP |
| [#336](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/336) | `07e2a2b76b442c0e7de1840cf07c55d3daf268ab` | Update recovery |
| [#337](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/337) | `c77ca5e7c5750bbf8e30fd3ad762f5531168c0ba` | OPC resource budget |
| [#338](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/338) | `145a69ad1b1ff485b16fcc803ffbb08fe51eab87` | Transcription lifecycle |
| [#339](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/339) | `de76f694b9780ccc85a7ca8924b85c169edeab16` | Storage/cached receipt |
| [#340](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/340) | `bd4cf29750eb8b8c474df5fdd699535caa2f9fcd` | Music stage scanner |

Confirmed context conflicts reconciled: #340 replaces only _stage_budget and retains initial/in-loop/final cancellation; #322 preserves raw ADTS ID3 tags and Vorbis checks while adding exact AAC movie timescale and the pre-stop cancellation guard after frame-mapped segment validation; #331 preserves #326 strict sizes, duplicate-path rejection, held-identity checksum and final recheck while carrying verified renderer receipts into journal admission; #329 reconstructs prior constructor with its advanced mode/builder, then applies bilingual constructor preserving those controls and MODES=FEDERATED_MODES, event bindings and distinct mnemonic A. #314 shared translator blob identical; no competing implementation. Exact hunks first reconstructed original candidate source on all automated overlap merges. No claim of semantic correctness merely from textual composition.

### Fresh evidence, Linux, Python 3.13.5, pytest 9.0.2

Local /mnt/data/res15-cycle7, sh replay.sh: 169 selected isolated/replay PASS across eight lanes. RES04 14, RES05 17, RES07 25, RES08 20+2, RES09 22, RES10 25, RES12 22, RES14 22. Matched 21 of 22 selected source excerpts using length/FNV-1a, exact CLI full blob 8389dcd78aab5d918606f6b2b74b402835521a55, nine local published test blobs matched. RES08 convert_item differs from its isolated harness due prior changes: two route tests ADAPTED ONLY; older encoder facade for preflight tests, not full composed module. Controlled dependencies remain in all harnesses. #335/#314/#318/#319/#320/#321/#322 player/#329/#330/#331 runtime NOT_RUN this cycle except combined encoder probe. No full package result.

New native encoder probe: python encoder_probe.py, FFmpeg 7.1.5, 22/22 actual encode/probe/decode checks: M4A/M4B/ADTS AAC and Ogg Vorbis, three sample rates, mono/stereo, odd 137-frame remainder, Ukrainian tags, source SHA unchanged. Exact encoding_options excerpt length 1596 / FNV 74394585 in composed blob f80855935217f143ff6b4ca813bec5a41069f19b. Controlled valid preset class, not full service. All 12 M4A/M4B presentation durations exact at source sample timescale; decoded AAC padding measured separately. No physical listening/playback. All 18 final acceptance rows OPEN; no new language-specific inference or installed Windows/NVDA evidence. Full checkout git ls-remote DNS error; full pytest and both complete end-to-end routes NOT_RUN. Signing/rollback, model rights and actual models NOT_RUN. No final compilation/installation. Next: full package/route execution; reconcile any new candidates and SBOM stale count assertions; qualify model/native/accessibility/rights gates.


## Інтеграційний цикл 30.11.2026 — 144 компонентні PR

Frozen base `e7a9223e54692c118bb811062fa46fc4f7d37ae7`; preceding matrix `7f985a7a1adc5a059d87e6b4852e41638d3b40cb`; composed source `d38b0334d8b1490abdd26a28fc471090675bfd8c`, tree `38a264b7bf242645d57feb086e572a8b77812247`. All 18 frozen #341–358 composed. 43 changed paths from preceding candidate (21 added, 22 modified); 347 from base (186 added, 161 modified); zero deletion, mode change or outside-product path. GitHub PR #251 open, draft, mergeable, not merged; no PR-triggered workflow runs returned for source. No changes to canonical or working base.

| PR | Frozen head SHA | Composition |
|---|---|---|
| #341 | `26985603e37f897e160d7e2a62c4c56c43bfcb32` | Exact blobs: reader history |
| #342 | `d856aa0f7bd20f5c80bcd7f79e8392c7d37eae05` | Exact blobs: OCR |
| #343 | `43cfa3defe6a0faa0019dbd8e16f05dfe24c3b23` | 5 exact hunks: stream evidence |
| #344 | `ca537add890afe0e56fc2d05e2ab8d44c7186ec9` | 1 exact hunk: reading copy |
| #345 | `7052728be47f2506280a11f0c98bf4db952f02e3` | 3 hunks: subtitle revision, preserve clip revision |
| #346 | `74fd981198e2e5a3cc5b23e9a6424048b4298ec2` | 3 hunks: cue identity, retain strict PCM geometry |
| #347 | `cf4e1cd17aaa0f309d2afa1b7b986413f7b9ae75` | Exact SBOM blobs |
| #348 | `f57344c14f271ee4c84b3001de60d3391200a4ba` | 3 hunks: manifest cancellation, retain verified input stream |
| #349 | `bd5cd3d7506fc59bf87b507416eb6307533447fb` | 4 exact hunks: activation authority |
| #350 | `238e8ed8789a104093e79cfb30981a47f0d99729` | 2 exact hunks: inspection identity |
| #351 | `c0b27a5ceb983b4d90c6187c3ae2d077c5242f6c` | 3 hunks: master and cancellation, retain frozen partitions |
| #352 | `917730142dcb42625b68b7c188addd7c32d7cf6b` | Exact translation UI blobs |
| #353 | `2b27a1e7f6f3b32c16cc3844b8d9ceebfdc9934f` | Exact anchor/snapshot blobs |
| #354 | `860510e561333209721095a603bb62c9c5863b90` | Exact UI blobs, identical existing shared translator |
| #355 | `bad99b1c25fef6386424e4d46895958aefe53d2c` | 4 hunks: editable effects, preserve shared plan_production |
| #356 | `5ccb60cdcb29e9a1d728b73dcd615113ce1b494e` | 3 exact hunks: book review and journals |
| #357 | `86ff9516e1847fae4726fc866296e34d3644f222` | 5 exact hunks: Save All |
| #358 | `d5c97a99cdeba980cda8cabb76b623ba598b2cdc` | 3 hunks: clip admission, retain short-clip DSP |

Six actual context conflicts reconciled (#345/#346/#348/#351/#355/#358). Original patches first reproduced exact original PR file content; adapted contexts retain existing protections. Six candidates composed from exact blobs with one identical shared file; remaining twelve composed by 39 validated hunks. Textual composition is not semantic acceptance.

### Fresh local source replay, Linux Python 3.13.5 / pytest 9.0.2
275 successful test executions across nine controlled scopes, plus four subtests; not 275 distinct exact full-package tests. Counts: RES03 28; RES04 31; RES05 10; RES06 16; RES09 18; RES11 53; RES12 31+26; RES13 32; RES14 30. Local paths under /mnt/data/res15-cycle8/replay. Commands: reproduce.sh in RES03/09/11/12/13/14; RES05 RES05_SOURCE=integrated_after python -m pytest -q test_res05_cue_admission.py; RES06 PYTHONPATH=$PWD/integrated-after python -m pytest -q test_res06_inspection_identity.py; RES04 separately reproduced integrated-after setup and PYTHONPATH=runs/integrated-after python -m pytest -q test_res04_master_admission.py. Initial multi-scope command timed out before RES04, separate 31 PASS. Ten published test blobs matched. Exact current source blobs: mastering.py 458148e19fa35c1c0aba0e6706f51e2b53451748; anchors.py 861f926e10447ba59ae07b75954ee9b27028735f; span_snapshot.py 40a8e3f381a264d2c5735c82501185d81127ec75; reader/context.py 5253f61f57d9fb92b361a8b1ebeae0fc96b734a6; reader_appearance.py cf184838533e8779e4df6334ab89371c93c8ed7d; export_destination.py 2cc82eff08eb95c4b7045456e6310092e1f97e2b; shared translator 7b36b90dd7da4b5cae2bda8e794068ec53f5e066. Selected current-source excerpts verified by length/FNV-1a32: book five methods, cue 3612/80036188, _archive_manifest 4167/162e3a74, begin 1711/455a9bfc, jobs 2760/70f5e719, SBOM validate 3365/6b946eb5 and load 573/236fddc6, wav_info 4336/cde3a8a5, player.inspect 1285/d0360f5b. Complete local_tools.execute differs due integrated #355; restore_project route is older base-patched harness, not exact current. Corpus probe: real SQLite FTS5, 1015 synthetic records, en/uk/sk three queries precision@2=recall=1, six exact anchors, three separate note results. However archived topic_search.py d1db9a0ad19724b5e25b4f88aeca92bbbde6adf4 differs from current 8e6eaab819035bb57efdb2856ef3f7626755c4f3; do not treat as exact current search qualification. No new language model or acoustic result.

New pending #359–366 frozen after composition: #359 OCR staging (disjoint), #360 WinMM epoch (overlap playback.py), #361 reader file identity (overlap narration_text.py), #362 music checkpoint (overlap music.py), #363 voice authority publication (overlap voice_profiles.py), #364 transcript Unicode (overlap transcription_quality.py), #365 SBOM count CI (two .github workflows outside product, separate review; do not silently apply), #366 bibliography admission (disjoint). All final rows OPEN. Direct Git clone DNS unavailable; full integrated pytest and both complete end-to-end paths NOT_RUN. Actual model inference, acoustic/listening, native Windows/UIA/MSAA/NVDA, rights/signatures/rollback NOT_RUN. No final compile/install or merge. Next: reconcile pending work; full-package source test and two end-to-end paths; real model/Windows/rights gates.


## Цикл 9 — 30.11.2026: 160 компонентних кандидатів
База e7a9223e54692c118bb811062fa46fc4f7d37ae7; попередня композиція 7e73a02de2b8ab1a41ba22e337a77a8cd3331a28; новий source commit 6730ae8be8b0b3de278f14be39cc488778320824, tree 10015561df24bb1d602d6d26486457b5400b323a. 39 змінених шляхів (18 доданих, 21 модифікований), 0 видалень, 0 змін режиму або поза carr-library. Порівняння повних нетрункованих дерев: 375 змінених від робочої бази. 16 PR складено, не злиті до base. #369 helper identical, reused. 7 прямоконтекстних патчів (360/361/362/370/371/373/375: 17 hunks), original replay matches full candidate source; #364 prefix splice retains WER; #363 class composition retains language validation and cancellation; #374 moved new helper to unique build_bundle boundary retaining #347. #373 additional correction: mandatory plan= typed project passed in book_export._source/_existing and BookAudioService._saved_completion; both stage and reuse callers pass reviewed project. Source contract correction; independent exact-fragment replay before 16 FAIL / 2 PASS, after 18 PASS; existing full-package regression NOT_RUN. No final build/install.

| PR | Frozen head SHA | Source composition |
|---|---|---|
| #359 | `4ea0570f9fa332d5ed83129355c08fa6ee092741` | Exact blobs; OCR staging |
| #360 | `edcfe8c61ca2b99af2b8eebd1411a3ccad88fbc1` | 1 hunk, WinMM epoch |
| #361 | `873c06e1eecd58e1c096bc69d2731090e05c478c` | 2 hunks, document reader |
| #362 | `bd2e94f72ca101e761337d04909b234fde8b3fab` | 1 hunk, music checkpoint |
| #363 | `9c55b82f5f5b090cd0e01ded560b0cb9222270df` | Class composition; 13 isolated replay PASS |
| #364 | `d3ef29b7c2eb8c52ab16fc462d95cf28824cee8e` | Prefix splice; 46 exact module replay PASS |
| #365 | `d427d509a583c7fbb03266ebee0faf03d4475330` | PENDING entire PR; two root workflows, no trigger changes; preserve coherent test IDs |
| #366 | `cdc855a8a143b7d4f083a904aa87f49949f7e6e7` | Exact blobs; 23 helper replay PASS |
| #367 | `3aef655b082cc9268d2fa5781169b074c97020ef` | Exact blobs; rollback runtime NOT_RUN |
| #368 | `d0e3b6bf7cd28e085e9724b0fb316ce19e6481d3` | Exact blobs; 21 isolated replay PASS |
| #369 | `0906689511de7ba07950d144ae0ebfb5518fe4b3` | Exact blobs, shared helper identical; 20 isolated replay PASS |
| #370 | `bd4a85f8f6e050e628bfb76e0d692a8579904cdc` | 6 hunks; structured translation |
| #371 | `3de49a08f19fdb16ed675077622203fb6e0d4b80` | Exact orientation module, 1 page OCR hunk |
| #372 | `100345d3726619b48d51a4b939942c7cdecc40f4` | Exact blobs; 28 isolated replay PASS |
| #373 | `ba437a7a9f9c1145d912874855c43b2496e7ef64` | 2 hunks + typed plan contract repair |
| #374 | `d0891faf49be9d44aa2e49c126d2bc0c22842578` | 4 hunks, helper insertion context adjusted |
| #375 | `42d8ff1f52662585427c1a365d8e493470efa9a7` | 4 hunks; 30 isolated replay PASS |

Fresh local component replay: 13 managed voice, 30 Piper, 46 transcription quality, 21 translation picker, 23 bibliography file, 28 DOI/URL, 20 page context = 181 PASS in separate harnesses, exit 0. No native UI or real model inference; reference-link functions and picker methods transcribed, class tests use controlled dependencies; transcription quality full exact module; page context and anchors exact blobs, fake wx. Six new test blobs and existing context test match published tree. Local command: cd /mnt/data/res15-cycle9 && sh reproduce.sh. Full checkout DNS unavailable. Other integrated components not rerun here. #376–384 discovered after freeze, pending review. All 18 final acceptance rows OPEN; real document→library→search→citation and script→voices→takes→scene→export→restore NOT_RUN, actual models/Windows/NVDA/signing/rollback NOT_RUN. No paid service or private recordings.

### Додаткова фактична перевірка міжмодульного контракту #373
На Linux Python 3.13.5 перевірено exact _verified_output, _source, _existing, _saved_completion (5 локальних before/after fragments matched length and FNV-1a32 to GitHub; not cryptographic). Three call routes × three valid receipt geometries (1/3 WAV chapters and 2 MP3 chapters), plus three invalid cases each (changed file, format, chapter inventory). Real temporary files and SHA-256, controlled typed project/broker/JSON and publisher boundaries; not actual audio decoding. Before 16 FAIL/2 PASS, missing mandatory plan raises TypeError; after 18 PASS. Local `cd /mnt/data/res15-cycle9/book-contract && STAGE=before python -m pytest -q --tb=no -p no:cacheprovider test_book_contract.py` exit 1; `STAGE=after python -m pytest -q -p no:cacheprovider test_book_contract.py` exit 0. 199 fresh passing checks across isolated harnesses this run (181 + 18); no full-tree/Windows/actual inference qualification. Donors rechecked: #99 merged to canonical, #152/#173/#199–202 remain open, unmerged, not mergeable to their canonical targets. No broad transplantation.

## Поточна композиція №11 — 2026-11-30
Попередній matrix/evidence head `7bb39368e863698346e9f2d0510b9901d694241b`; новий source commit `b047367f4060ac0c39060d54f152234f0f15bc12`. 11 PR складено в 26 шляхах (14 вихідних, 12 тестових); 390 змінених шляхів від робочої бази; 0 видалень, 0 поза carr-library. GitHub tree comparison: усі три recursive дерева нетрунковані. #365 залишається окремо: дві root workflows та пов'язані test IDs повинні бути узгоджені цілісно, без випадкового запуску кінцевої збірки. Відкладення не є PASS.

| PR | Frozen head SHA | Source composition (not runtime qualification) |
|---|---|---|
| #376 | `242ddf0411063c8823e4f32107d2417206652d4c` | Local model label, cancellation; retain strict envelope; new composition not exact prior candidate |
| #377 | `65e92a3ae01d5629870423e3e739d9a4eb032652` | Chunk identity before continuation and assembly; retain fractional tail and _assemble_music_chunks |
| #378 | `3661fc88d860bd3b91063354d4f14a4dea699cf1` | 3 exact hunks; exact integrated source/model/test replay 34 PASS; TCP 23 PASS |
| #379 | `c6adc10447d5fbc50e2140b1597b96d96f3e11ce` | Seek plus adapted clear order, preserve #322 |
| #380 | `07df70eca07cb66b09ff46a2113dfb9f0b698cad` | Strict worker JSON and selected byte comparison, preserve #238 |
| #381 | `435c610d8022752b4273896ca2e7f21aa3a4527b` | Exact broker/models/test; read_json exact context preserving #218 |
| #382 | `637448d35f2c5366f8c9ed69234a6dfd863f0c19` | Mix cancellation; exact composed blob a132e9dc6ad28967cdf4672be821aadbfe289059 matches reported integration |
| #383 | `361f941ab00949e18b615cf2d5d17050ac24b13f` | Exact VoiceWorkshop source/test blobs |
| #384 | `506b439b2a5009513c07803d223c095487a57d66` | 2 exact hunks, preserve other FFmpeg revisions |
| #385 | `9de389e2f5c71c8293d8181dd8794f7c9a1d6fdf` | Preserve #302 _invoke and cancellation, #355 parser defaults consumer |
| #386 | `b6134bff3ae42b82ed21f2fa028b58cb494ee25a` | 3 narrow hunks; keep #294 strict JSON and max_steps; two new tests NOT_RUN |

### Фактичні повторні тести цього запуску
#378: точні Git blobs translation_local.py `4aea191cd9f6c28186081bac9eaae10de2548234`, models.py `a7ca04dd22ed13df3776f7c5283443a36b36285d`, test `32ce732bcbd79bce26bb4b1870ef3557be5cf74c` підтверджено git hash-object і порівнянням нового дерева. Linux Python 3.13.5, pytest 9.0.2. Команди: `cd /mnt/data/res15-cycle10/translation && sh reproduce.sh && sh reproduce-tcp.sh`. Base before 22 FAIL/12 PASS, integrated before 22 FAIL/12 PASS; base after 34 PASS, integrated after 34 PASS. TCP before 6 FAIL/2 PASS; after 23 PASS (8 new + 15 compatibility cases). 57 PASS on composed source, 34 additional duplicate base checks (not unique). Actual local TCP, synthetic JSON replies, no real model inference. Except #386 guided source replay below, other new PR tests NOT_RUN in this integration run; earlier component reports belong to their own source. No full checkout (Git DNS blocked), no Windows/NVDA, no native audio or final build/install. All 18 final requirements OPEN.

### Verified changed-path registry
| Path | Previous blob | New blob |
|---|---|---|
| `carr-library/scripts/supplied_asr_v43_bridge.py` | 7d585980f601357c0ef5406801c4328bebe6072c | c4a0e4748e40b23883cd8de4412b6c9b53cf088a |
| `carr-library/src/carr_library/assistant/llm.py` | 1d1f23cd6997110b1d1cdbece60811066c754df7 | 89677350de76efc7e3318e4362c46800d266a978 |
| `carr-library/src/carr_library/assistant/local_tools.py` | 5e4405ead43e5a10cc704258416a1ff20972bb01 | de39197e337f3b61b668abad9ab556e0c573eecf |
| `carr-library/src/carr_library/assistant/planner.py` | 1703c57891ad0a8760509db40c5ffc907bee7661 | 9015668a3c50f467bd99d1267d708936e9150caf |
| `carr-library/src/carr_library/assistant/production.py` | 9752a5b6e27c5f0645fd13612a02dbb49cbd04e3 | 73ad281350a53ac8cfa1cbd3f667dae9efcaeb48 |
| `carr-library/src/carr_library/assistant/translation_local.py` | c37dcd1c2d1d85f86793821799e37d408f3fe020 | 4aea191cd9f6c28186081bac9eaae10de2548234 |
| `carr-library/src/carr_library/audio/clip_audio.py` | 6786e3f70b6e0d1a60d364b63d137da9108549f8 | a132e9dc6ad28967cdf4672be821aadbfe289059 |
| `carr-library/src/carr_library/audio/ffmpeg.py` | 8eac5db3cc95656810b88d8e66ff9277fa11330a | 0d7b56b862684374177d5f9b8284b9d47ee3dbf3 |
| `carr-library/src/carr_library/audio/music.py` | 5914ebdec3f30a5a17077c2eb30ed7de37c902f5 | d0f7f6361c83c7b4251a38829562bc1a78c731fa |
| `carr-library/src/carr_library/audio/player.py` | bba1f55f5d158f58ab6f2a1c5f1d1d50bf23c578 | 9bda02167c5d976f9e419b926b672bb78125b684 |
| `carr-library/src/carr_library/audio/voiceworkshop_review.py` | 33cbb369dc05aa875d44d44da16ea1dff518c693 | 102121ff5c4ba5672f1c99859256a3275532c7cc |
| `carr-library/src/carr_library/operations/_state.py` | b91586be48c8f71d232ab5550677bee14f3d22aa | 511565e2df59f5f5388e20a8e846cacc2cae4caa |
| `carr-library/src/carr_library/operations/broker.py` | 7a472bcc07a8f0de289e0f278fd9f7747728a3da | 7e490f51850d38a0dcca2aaa727fd2eeac73067b |
| `carr-library/src/carr_library/operations/models.py` | 2cbf7ebddfa4492ca2b0774a1cf9e6be42f915af | 1ab16c8dbb2cfb244d04be288f5b78d8e48b6543 |
| `carr-library/tests/assistant/test_res06_audio_plan_studio_defaults.py` | new | 9c29474bb43762c6400443359ef0a5eab26cb9cb |
| `carr-library/tests/assistant/test_res06_guided_geometry.py` | new | 6d8e33c1da09e0ba944db4b02bd3b350dd6d404c |
| `carr-library/tests/assistant/test_res06_guided_source.py` | new | 283d9662b9491046623679eebbf649bb3191bb06 |
| `carr-library/tests/assistant/test_res06_proposal_authority.py` | new | 98b0ad3390f70524b5b5ce86f53d5b2412f91d10 |
| `carr-library/tests/assistant/test_translation_local_wire.py` | new | 32ce732bcbd79bce26bb4b1870ef3557be5cf74c |
| `carr-library/tests/audio/test_bounded_seek.py` | new | a1c6e1fc5d4b2826997b5d4edc2f4969e66bf1b5 |
| `carr-library/tests/audio/test_res04_mix_cancellation.py` | new | 795a326076ec4b10fdd2800c11cb1d651c9ea0bf |
| `carr-library/tests/audio/test_res04_voice_admission.py` | new | 30482e66c775d59f248837d3a969df3bfa9b09b0 |
| `carr-library/tests/audio/test_res05_assembly_identity.py` | new | 5756ab729c94597d14ecb7a4093769901fc6ae94 |
| `carr-library/tests/audio/test_voiceworkshop_measurement.py` | new | 20232ec2f1a15405942a1b2810241691c30bcc5b |
| `carr-library/tests/test_res07_worker_metadata.py` | new | ddf8629b0fecf5e85659f192efbe17f2c9b1d043 |
| `carr-library/tests/test_res12_resource_boundaries.py` | new | 611d259298fec37778377d92454f8a6073a0a044 |

### Додатковий повтор #386 — буквальний маршрут до плану начитки
Точні Git blobs planner before `1703c57891ad0a8760509db40c5ffc907bee7661`, after `9015668a3c50f467bd99d1267d708936e9150caf`, integrated models `a7ca04dd22ed13df3776f7c5283443a36b36285d`, test `283d9662b9491046623679eebbf649bb3191bb06` звірено git hash-object. `cd /mnt/data/res15-cycle10/guided && sh reproduce.sh`: before 17 failed, 6 passed, 1 deselected; after 23 passed, 1 deselected. Українська й англійська, CRLF/CR/form-feed, Unicode separators, trailing whitespace, literal command-like payload and plan JSON roundtrip. JSON input preview test deliberately deselected because exact validation.py dependencies not materialized. #386 separate geometry→plan_narration tests NOT_RUN, so no renderer acceptance. 80 fresh component/TCP PASS on current source scopes (57 translation + 23 guided), 34 additional duplicate base checks, not whole application.


## RES-15 — 02.12.2026 — приймання #1025 і актуальний receiver f1d613f

Frozen source receiver `f1d613f74f8613916c4bcee08c60401f68285b26`; donor #1025 `1c4e7e83a359d52e085fa72c12393c7f3d30e3d4`; common ancestor `c0f60d2fce508591bd9cf86a1da9a4a1bcd0b02c`. Three complete recursive trees: 2760 / 2781 / 2760 leaves respectively; 34 receiver-side paths, four disjoint donor-side paths. Preserve exact receiver source and accepted changes (#1033 progress/rename, spatial effect presets, PCM reopen, wheel evidence and update guards). No production source replacement.

DONE — independent log audit of [run 46824618391](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46824618391) at donor SHA: Windows [job 143266506601](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46824618391/job/143266506601) 55 strict distinct test files, 2242 PASS, 0 FAIL, 0 SKIP, exit 0 for each file; separate vault 32 and inventory 4 PASS (8 subtests), total 2278 test executions; Linux [job 143266507238](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46824618391/job/143266507238) 115 PASS plus 8 subtests. No summing across operating systems. Real Flite/FFmpeg plus synthetic loopback HTTP studio route 16 PASS included in 2242; OmniVoice profile/manifest/PCM 217 PASS included, no neural inference claim; restore/search 211 PASS included; delivery/update 138 PASS included. Historic artifact 15578250616. All source results bind to donor, not new receiver.

New test-only correction: the four generated bind/event interleavings were structurally inapplicable because bind does not read the progress event. Enumerate only applicable combinations, and explicitly assert no event access for both valid token and token-free bind. Existing 60 applicable interleavings retained. No production change or suppression of meaningful failures. New tests NOT_RUN at publication. New strict Windows gates cover five progress/rename files, six role effect/PCM reopen files, and one wheel evidence file. Existing Linux download identity gate retained on updated source. All gates require exact source. Actual product install, actual NVDA, physical recording/playback, neural voice/ASR/music/translation quality, and release signature/rollback remain NOT_RUN here. The 18 requirement rows and independent language dimensions above retain their final OPEN states; historical component and installed subset evidence not promoted.

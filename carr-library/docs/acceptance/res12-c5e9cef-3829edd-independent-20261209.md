# D15-C: independent bilingual application recovery review

Date: 2026-12-09. Review scope: ordinary source application Save All, abrupt process death, durable draft recovery, backup, restore into another library, saved permission refusal, and subsequent reopen with native keyboard input and owned NVDA.

## Decision and exact source boundary

**The accepted bilingual D15-C scope is supported by the successful c5 EN job and the successful 3829 UK job below.** Each supplies all four complete application phases. The failed jobs remain failed and are recorded separately. This review does not manufacture a green workflow conclusion by combining jobs, and does not claim the additional 3829 EN execution passed.

Both successful qualifications execute the product source at receiver `802546aad246890a0d3d6b47a56c9253715f8af0`, whose `carr-library/src` tree is `f13f2f4187680356ab2874b3060855176ff158ce`. Their qualification commits differ in endpoint timeout handling and its source contracts; their application recovery probe and product source are unchanged. The review independently matched all 288 distinct loaded product/bootstrap module SHA-256 values in each locale to that exact receiver.

The reviewed integration target is `c5259bf6ca20840d974a36c879a3428eff0ff3e4`, full tree `da4891e8611661166bfc2be3580aaf7ce944f466`, product source tree `ddb7e911fe220274f34576270ae543b92d2ae3ba`. Carry to this target is a scoped source compatibility decision, not a claim that the native jobs ran at c525. The compatibility argument is given below and in [the common-candidate report](plan7-c5259bf6-common-candidate-carry-20261209.md).

## Primary evidence

| Locale | Qualification source | Successful native job | Artifact | Strict source cases |
| --- | --- | --- | --- | ---: |
| EN | `c5e9cefd5a478d9bb78fe72b102761a6d7eeb015` | [48313044326 / 148335331380](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48313044326/job/148335331380) | [16290992670](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48313044326/artifacts/16290992670), 5,876,545 bytes | 449 |
| UK | `3829edd06f58ed4d9a96e035c156915df01050fa` | [48314081439 / 148341820320](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48314081439/job/148341820320) | [16288864979](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48314081439/artifacts/16288864979), 6,121,327 bytes | 451 |

Both strict source cohorts had zero failures, errors, or skips. ZIP integrity was independently verified before examining the extracted phase receipts, console logs, speech transcripts, runtime/preparation receipts, and recorded WAV files.

| Item | EN SHA-256 | UK SHA-256 |
| --- | --- | --- |
| Artifact ZIP | `71996a97d3a1210e9dc0701b99e84e4813a051f9996ee82d2063fffd1b696c21` | `9b841e2658101076ed1e1fb6a69c8a770bf6d5f822aa4a56534520f84b8c25b7` |
| `application-*/result.json` | `494c74f7c37d3bb52f03ba84bf46287de3459c8bdf28f79c0e55dd6146329146` | `458a348811e1d4dbb495e7a421cf09d060b5c3ceedbb8d90fdb25000d9ee9f7e` |
| `profile/resonance-speech.jsonl` | `9b424540a90dd5a961d1ed90fef54dad5a442d30cc51ff3350f56378bca4ee4d` | `5f6c1b32b581c330afbfdc55160298f96091624206f0576f402af8ab3534ee1d` |

## Actual application phases

The first phase deliberately exits with code 73 after the application has persisted the saved note and a separate pending draft. Its child receipt is `READY_FOR_ABRUPT_EXIT`; the parent observes the intended exit and verifies the durable data. The subsequent phases use ordinary application close and each exits with code 0. No failure receipt is silently substituted for a completed phase.

| Locale / phase | Actual application PID | Observed exit | Recorded native keys | Required speech assertions |
| --- | ---: | ---: | ---: | ---: |
| EN save-crash | 1508 | 73 | 27 | 1 |
| EN recover-backup | 3448 | 0 | 60 | 3 |
| EN restore | 6560 | 0 | 119 | 2 |
| EN reopen | 2172 | 0 | 90 | 2 |
| UK save-crash | 7880 | 73 | 27 | 1 |
| UK recover-backup | 6332 | 0 | 60 | 3 |
| UK restore | 5332 | 0 | 143 | 2 |
| UK reopen | 3368 | 0 | 90 | 2 |

The parent retains the native process handle, checks job ownership, observes process completion, and records the actual exit before cleanup. Each phase receipt SHA-256 matches the parent result, and every parent durable recheck equals the corresponding child durable snapshot. These are separate application processes, not repeated calls against one surviving desktop instance.

The saved note is exactly `Native Save All note survives application death.` The durable pending draft is exactly `Uncommitted native recovery draft survives application death.` After the deliberate exit, the ordinary recovery interface exposes that draft, an explicit save makes it the durable note, and the checkpoint is absent afterward. The original source SHA-256 remains `092bf2e5d2fd7eee57460a6ccf91bebb896c5c6b724961e4f7e39880d98ba532` through all phases.

Before restore, the original library root is detached and the previously approved output directory is removed. Restore and reopen preserve the recovered note, original source, and original saved permission record. Permission-record SHA-256 is `778ab25d02fb254ac23f8b6e5f680a6a2f2c1013c3b871ff00920770bcb0dc4c` for EN and `09a931db04d97346a4d8f26300ffd4577f27a2629f7cabea5290190893a511e7` for UK; these values differ because the two independent fixtures have different original scopes.

Both restore and reopen explicitly report all five permission checks: original scope visible, original record unchanged, unapproved copy detected, Run disabled, and current folders empty. The relocated job requires attention. An actual attempt to resume with the old permission returns `PermissionError`, recorded as `old_permission_execution: REFUSED`. Backup preservation therefore does not transfer the former library's authority into the restored library.

## NVDA, focus, speech, audio, and cleanup

Both jobs prepare official portable NVDA 2026.3.2 from the pinned distribution. The distribution digest is `daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e`; the prepared `nvda.exe` digest is `23cadc236ad260d237c3ae3e6f2f3a58fc669f8bde6d9529a680a5a921037871`. EN owns NVDA PID 1952 with eSpeak voice `en`, language `en-gb`; UK owns PID 1140 with eSpeak voice/language `uk`.

The EN transcript contains 760 unique events and the UK transcript 839. All eight required assertions in each locale were independently matched to their exact `synth_speech` records, required text, owned NVDA PID, the current phase's application focus PID, and a nonzero focus HWND. Every referenced speech timestamp falls inside that phase's capture interval using the shared `perf_counter_ns` clock. Separate monotonic clocks were not compared. This checks fresh speech and current application focus; it does not rely on a stale text buffer or an unowned screen reader.

All eight recorded WAV files were independently hashed, and their RIFF `data` chunks were separately hashed against `audio_sha256`. PCM length equals both `audio_bytes` and `captured_bytes`. The receipts contain actual WASAPI loopback capture, nonzero samples, packet counts matching their packet records, stable selected endpoint identity before and after each phase, no capture error, `owner_stop`, and `OWNED_RESOURCES_CLOSED`.

| Phase | EN WAV SHA-256 | UK WAV SHA-256 |
| --- | --- | --- |
| save-crash | `9378b09a0d002e7515d86b080151df7d067da302d10269e89bf185116a61d748` | `8693b4643af44f1cc4140d13a0d11a96ac8910f9a38be06b559dcb160b792866` |
| recover-backup | `aa684d083ebc207d3f89529aef31476afa1e3a755e8e7e2a19aaf39fe1b66e64` | `0dd51bb534105ea6944d5f3a072597d49482e06f3c45b57417f9953d56777c84` |
| restore | `536cf709b7608bb847081f253d3a9aa698d50ceaffd43471822ef02237c49f84` | `8b7e7fdec1f1a2f70140796ac596d851b9e2f668418cea795e9feef182c78c1f` |
| reopen | `507bbd10948f97d17e55204b7150d8097b4c6fa0b4d4f773a3a0427a88722e6e` | `6155373b229419568676271969f1158c6788bf5036c8453dce65bd21adc3aec5` |

The bounds remain explicit: endpoint loopback does not establish speaker/process attribution for every audio sample, and the native-feed prefix observer does not establish full rendered-speech attribution. Their `speaker_or_process_identity` / `render_audio_acceptance` fields remain `NOT_ESTABLISHED`. Physical keyboard use, manual listening, physical power loss, final application build, and application installation were not run by this source qualification. The input is native emulated foreground keyboard input.

Both owned NVDA processes receive WM_QUIT and exit 0 without forced termination. The signed audio preparation/cleanup receipts pass. No ambient NVDA instance or unrelated application is treated as an owned resource.

## Failures retained and reconciled

### Earlier daf9 EN native crash

[Run 48309446762, EN job 148322395919](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48309446762/job/148322395919) completed the first two phases, then failed during restore with COM `0x80010108`, a native access violation, and no complete restore receipt. Artifact 16288770899 has SHA-256 `4802a2ec19912db1263c2312ba35053bab48405760a7028a77816010ba403523`. Its result remains FAIL.

The subsequent c5 qualification changes `faulthandler.enable` to `all_threads=False`, retains fault-thread diagnostics, records the observed child exit more clearly, and uses the existing localized permission notice. This is a diagnostic-boundary correction, not a changed product persistence implementation or a weaker restore oracle. CPython's Windows fault handler performs its stack dump before returning `EXCEPTION_CONTINUE_SEARCH`; restricting the dump avoids inspecting all foreign threads during the exception. The [CPython 3.11.9 implementation](https://github.com/python/cpython/blob/v3.11.9/Modules/faulthandler.c) supports that mechanism, but the exact native root cause is not proven. The successful c5 EN restore still logs 17 COM `0x80010108` diagnostics, records no access violation, and exits 0. This supports the diagnostic-interference hypothesis without converting it into a causal claim.

### c5 UK preparation failure

[Run 48313044326, UK job 148335332213](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48313044326/job/148335332213) passed 449 source cases, then timed out during the 15-second `Win32_Process` inventory used by portable NVDA preparation. Application qualification was skipped. Artifact 16291699281 has SHA-256 `ffcdb7efbfac11ec03dfd3bf7a76d60fe565691963403956a361f417fda37ac6`. This is not a native application recovery pass. The already-existing successful 3829 UK job supplies the missing language evidence; this review did not rerun c5 UK.

### Additional 3829 EN destination-selection failure

[Run 48314081439, EN job 148341820271](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48314081439/job/148341820271) passed 451 source cases and the first two phases. Restore application PID 3744 exited 1 after the probe timed out waiting for `ordinary restore completion choice`; reopen never ran. Artifact 16291499727 has SHA-256 `709cd5d19f35640db4cd3544b8fd6b05b450b1256e0213dee90f632390af3bf5`.

Its actual NVDA `synth_speech` event 398, focused in restore PID 3744, reports: `Restoring backup: destination must be outside the source directory`. The destination chooser had not established the intended parent folder. The probe's directory helper types the requested path and then uses an unconditional `wait(lambda: True, 'native folder navigation delivered')` before confirming Select Folder; it does not read back the resulting address. The exact wrongly selected absolute path is not recorded and is not inferred here.

This primary evidence establishes a failed scripted destination selection and the product's overlap refusal. It does not show restore data corruption or a newly accepted permission. The intact timeout correctly leaves the run failed. It does not invalidate the complete successful c5 EN restore/reopen receipts, and no unchanged model/native retry was launched to conceal it.

## Compatibility with the composed receiver

From c5 to 3829, only the endpoint helper, its two added boundary cases, and the workflow source-case floor change. Finite positive remaining time is validated, and `_Native` receives `min(original_timeout, remaining)` so floating-point deadline rounding cannot exceed the validated budget. There is no deadline extension, endpoint identity waiver, or product persistence change.

The merged receiver additionally changes assistant plan snapshot validation, bounded search paging, retained-artifact verification, and cancellation plumbing. The exact `AssistantService._load`, `get`, `_report`, and `resume` ASTs remain unchanged between 802 and c525. The ordinary restored-job dialog callbacks are unchanged; its delta only supplies the existing stop predicate to running scheduling/resume operations. The fixture's completed one-source library search does not execute audio artifact production, scheduling, or retained-artifact publication. The stronger admission and bounded search changes have [676 strict source cases on each OS at run 48310885872](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48310885872), independently read in jobs 148327412994 and 148327413275. This review also independently consumed the integration owner's c525 logs: 248 strict cases in eight suites, including all ten application-recovery source contracts, and 78 loopback cases, all with zero failures/skips. The logs and exact commit binding are hashed in the common-candidate report; the runs were not duplicated.

Other changed observed modules are provider/translation handoff, API labels, native metadata support, and reading-desk labels/UI. The recovery route does not invoke provider requests, translation dialogs, live reading, or playback. `native_file_metadata` preserves the existing stream change-time checks while factoring a helper and adding a path metadata API for assistant artifact verification. The application, evidence draft persistence, ordinary save/recovery, library backup/restore, and the tested permission refusal path remain compatible. The 13 changed observed modules are explicitly accounted for rather than being described as byte-identical to 802.

[PR 3639](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3639), merged as `ebd3f3e30f5ab9e945de3d3c65f168d4c73b1c48`, carries this D15-C result. Retain the successful EN/UK job identities and all failures when electing a later common candidate. This report does not change direction states or claim completion of unrelated Plan 7, model recovery, final build, installation, or release scopes.

Addendum: the exact successor `795201de1673f0d7463d19fcfbd35c117e781139` changes only API dialog modal handoff ordering and its localized source tests. Its product source tree is `0e50c9a427aad2f6f861a3e01a7d9ed796dec653`. The exact two-file diff was read: the callback is retained until outer `ShowModal` returns and `Destroy` finishes, then queued, preserving the original library/profile guards. It is not executed by this recovery scope. The 77 passing source cases and the two deterministic old-code failures are recorded in the common-candidate report. This API-only successor preserves this recovery carry; later receiver changes are not implicitly included.

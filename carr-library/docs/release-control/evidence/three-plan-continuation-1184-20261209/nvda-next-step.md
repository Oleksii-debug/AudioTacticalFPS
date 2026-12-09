# Plan 4: independent addition to the existing review

**Verdict: product focus correction accepted at source and exercised successfully; full native qualification still FAIL at owned NVDA teardown.** No new PR, CI run, GitHub comment or product change was made by this reviewer.

## Exact scope and active ownership

The reviewed source is `2de37511b2a5516031df55eef341e7e8ad292218`, run [48416229171](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48416229171), job148704950737, artifact16339129095. At the original route review this was the PR3737 head. Later shutdown candidates are recorded below.

[Comment7567564082](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3737#issuecomment-7567564082) claims the shared shutdown helper and ownership contracts for lane RES08-OWNED-NVDA-CLOSE-5CF-20261209. That owner is preparing the MainFrame WM_CLOSE candidate and preserving normal exit0. Root already supplied the compatibility-window finding in comment7567661836. Reconcile the current owner's candidate before another implementation; claims remain advisory.

Our earlier diagnostic Close → Shift+Tab → Export alternative remains **SUPERSEDED_BY_PRODUCT_FIX**. Its475 passing source tests do not qualify the different published product change.

## What actually passed, in both EN and UK

The separate machine-readable inventory is `2de37511-passed-route-checks.json`; it retains every one of the20 identical named checks and all15 localized action receipts.

1. Official pinned NVDA/eSpeak started in an isolated profile. Original player Prepare, Play, Pause, source-time input, Tab, Shift+Tab, Seek, exact paused status, Resume, Stop and Escape checks passed. The native paused frame was240000 for original12.5seconds. Prepared PCM extent, actual endpoint-bound ordered tone capture, unchanged original recording and restored stopped playlist passed.
2. The same-recording service continuation completed conversion, durable job reopen, exported PCM equality, unchanged source/export, released broker leases and reopened WinMM/WASAPI playback. This intermediate service stage still explicitly declares its own converter/reopen UI as NOT_RUN.
3. The separate actual native converter stage executed12 Space actions in order: files, inspect, apply, prepare, start, verify, new, refresh, load, verify, export, close. The file, folder and name dialogs all settled with exact Unicode edit readbacks and owned PID/HWND chains. Folder confirmation used actual Tab then Space on IDOK.
4. Native picker return speech bound to Add files in both locales. Export returned with one matching fresh queued-speech row after the final picker boundary: EN242 after225; UK244 after227. The retained tail has no earlier matching transient Export row in this interval.
5. The native UI output job was complete1/1. Original/export PCM matched1440000frames,24000Hz, mono16-bit, PCM SHA256 `6fbb7995fce78f149984fadcab52e82d8d0629c4fbcf6f05917bab4e057f4656`. Export SHA256 was `f20019bc7434da61fa63ce9c6278c70b351bdececd853bdeb52b4bf9a4490c37`. Each locale retained its manifest hash and successfully reopened the persisted job.
6. Reopened native player Prepare, Play and Stop passed, followed by Escape and queue restoration. Both endpoint-bound captures matched the ordered six-frequency code for two cycles. EN had656 signal packets and611868 nonzero samples; UK654 and610306. Both capture backends reported owned resources closed and no capture errors. The full surrounding loopback capture also passed.
7. Actual Windows source tests passed467 observer contracts and449 product tests across12 modules. Independent local execution of the two changed product suites passed184 tests, with no failures or skips.

These are in-process route checks. Overall reports and the full independent retained-artifact verifier remain FAIL. Manual NVDA, physical keyboard, physical hearing and final installation acceptance remain NOT_RUN.

## Teardown evidence and source finding

Both primary NVDA logs first record Exiting and NVDA exit, then a crash. The main thread is in comtypes `CoUninitialize`; the UIA MTA daemon remains inside `RemoveAllEventHandlers`.

Pinned source:
- [NVDA core WM_QUIT fallback](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/core.py#L1089-L1115) calls triggerNVDAExit and pumps the queued cleanup after MainLoop returns. WM_QUIT does **not** simply bypass cleanup.
- [UIA termination](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/UIAHandler/__init__.py#L471-L493) waits only200ms; [line584](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/UIAHandler/__init__.py#L575-L590) is the observed native unregistration call.
- [comtypes1.4.16](https://github.com/enthought/comtypes/blob/1.4.16/comtypes/_post_coinit/unknwn.py#L24-L43) directly invokes CoUninitialize at the observed crash line.
- The [historical upstream change](https://github.com/nvaccess/nvda/issues/3442#issuecomment-155308889) deliberately limited the wait because RemoveAllEventHandlers could remain hung. This supports the known lifecycle limitation; it does not prove that the historical issue and present crash have an identical provider cause.

The current `wxWindowClassNR / NVDA` handle is the [compatibility message window](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/winAPI/messageWindow.py), not gui.MainFrame. WM_CLOSE must target an independently admitted owned MainFrame. Its [EVT_CLOSE binding](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/gui/__init__.py#L142-L149) reaches [onExitCommand](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/gui/__init__.py#L331-L340), which queues proper exit when askToExit is false.

## Concrete follow-up if the current owner needs live GUI retirement

The donor is `native_nvda_research_smoke.retire_director_nvda`: it runs only the owned shutdown operation on a worker while the native GUI dispatcher continues; its finalizer consumes the same future and never sends a second quit. Existing source contracts prove its dispatcher/ownership/failure behavior. They do not prove that it fixes this particular NVDA crash.

Transfer that lifecycle, rather than copying the function into an arbitrary stage:

1. Keep the final native GUI dispatcher and its owned lifetime available until shared reader cleanup completes. Current picker `extra_route` closes the last frame and drops its event-loop activator before `finish_owned_reader` starts. Do not retire NVDA during the earlier player or combined stage, because later stages still require it.
2. Preserve the existing outer ordering: finish the full render capture, collect the sampler, and record before-shutdown audio ownership before starting retirement. Early shutdown inside `extra_route` would move the lifetime boundary ahead of these gates.
3. Start exactly one owned shutdown future. The worker performs the admitted shutdown helper and its15-second normal wait/10-second failed-cleanup handling; all wx dispatch stays on the owning main thread. A shutdown-specific bounded dispatcher must permit the expected process exit; it cannot reuse a scenario pump that asserts NVDA is alive on every iteration.
4. Store the future and original observation once. Cleanup calls `future.result` when it exists; it calls the direct owned shutdown helper only when retirement never started. Preserve the existing primary error, failure receipt and owned-resource cleanup. Never retry quit after a nonzero exit.
5. Require normal exit0, no forced termination and the expected observer-stop transcript before retiring the dispatcher. Then finish owned window destruction, event-copy/environment restoration and the existing full retained-artifact verifier.

The pending WM_CLOSE change can test the official exit ordering independently. Do not stack a dispatcher experiment onto it without reviewing the current owner’s source and fresh result. Recording the actual exit code **before** the zero assertion is justified immediately as evidence preservation; it is not a fix or relaxed gate.

## Later shutdown source review (22:29 UTC)

Intermediate34de892b is rejected: it sent WM_CLOSE to the compatibility window. Successor d1d2495ae6785f5ec23486475065380660afd37e repairs the lookup to the actual wxWindowNR MainFrame, without a legacy fallback. PID refusal,15-second graceful and10-second failed-cleanup bounds, strict zero exit and retained nonzero returncode remain intact.13 targeted ownership/retirement source contracts passed in0.127s. The product dispatcher is unchanged; this is ordinary owned NVDA close qualification, not a live-GUI retirement patch. Exact native run48420260088 was pending at review. Do not promote the source result to native PASS. See d1d2495a-shutdown-source-review.json and34de892b-rejected-successor.json.

## Live-dispatch successor review (22:34 UTC)

Exact1bf55b98d241d8d73314ff0ff68fd720aa31c275 is ACCEPT_SOURCE_NATIVE_PENDING. It invokes the existing owned-reader retirement generator only after the final native playback, PCM, queue, source and endpoint checks. The real GUI loop stays active while one owned shutdown future waits. Final reader cleanup validates that prior PID/exit0/no-force/desktop-retirement receipt instead of sending a second quit. Remaining product resource cleanup permits expected NVDA exit and preserves the original failure. Outer capture and diagnostic sampler finalize afterward, with their checks retained; this timing change is explicit.18 new lifecycle contracts passed in0.25s. No previous suites were repeated. d1d run48420260088 was cancelled22:29:08; successor run48420701410 remains pending with no primary native result. The actual2de COM crash is not declared fixed. See1bf55b98-lifecycle-source-review.json.

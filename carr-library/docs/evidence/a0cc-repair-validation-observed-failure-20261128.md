# Actual a0cc repair validation — failed overall

This record is bound to commit `a0cc341320c6d9efaae6b4b610ecf821f19cdf42`, tree `45dc2e69832562560146031e9258bac1fb4c4d7f`, run **46169540384**, job **141054586312**, attempt **1**. The job completed with **failure at 2026-11-28T18:51:39Z**. The [complete JSON record](a0cc-repair-validation-observed-failure-20261128.json) retains every collection row, class-qualified runtime Counter, suite verdict and API step.

## Completed source population

All **27 required selectors** collected successfully: **796 cases**, **450 class-qualified function keys**, **28 qualified owners**. Every one of the plan's **662 tracked test blobs** matches the frozen source tree. The exact **72,407-byte JSONL** has SHA256 `3b5ecc2743413d4908ae9d0ea9812d5c782a56d971aaad8daf706ecf7ce0a80f`, matching the producer receipt.

All **796 cases started**, and the full runtime Counter equals actual collection with no unparsed markers. The observed result is **25 passing suites, 2 failing suites; 793 passed cases, 3 failed, 0 skipped**. The nested qualified Counter SHA256 is `f6dffb0942749156893d58f5336f1a3aea46c763fe4fac3356f311b57bca80ff`.

## Native settlement results actually observed

| Module | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| tests.audio.test_owned_audio_processes | 33 | 0 | 0 |
| tests.audio.test_windows_process | 34 | 0 | 0 |
| tests.audio.test_native_sapi | 53 | 0 | 0 |

The Windows module includes all **15 retained cases plus19 normal-settlement regressions**. The owned-audio module retains the immediate original-descendant handle checks. These passes are actual a0cc results. They do not qualify the later12 constructor cases, later CI-owner changes,3ad or5a01.

## Three observed failures

The resource case `test_active_timeout_is_stop_signal_never_forced_reclaim` raised `ResourceTimeout` while entering `broker.reserve(..., timeout=0, run_timeout=.01)`. The stack reaches the owner's initial `lease.checkpoint()` before the test's with-body. Its condition is `time.monotonic() - self._started >= self._timeout`. The module result is **67 passed,1 failed**. The trace establishes entry-time expiry; separate diagnosis and fresh execution are still required.

The two canonical common-backup cases again expected muted=True after restoring an explicit muted=False preference. Their module result is **35 passed,2 failed**. Source-only repair `d5ccb054a65a56df3a54912d9baf2f1ce7ea08c5` corrects that exact fixture expectation; this run does not execute it.

## Gate and artifact limits

The before-execution binder printed PASS for **2,193 tracked files** and **498 installed package files**. Its retained receipt digest is `829be320cd958c89f0dc05e628ee6930735c60ac4d813188ea1d427569c5c2b8`. This record verifies the printed identity summary; it does not independently read or rehash that receipt's full archive maps.

Source step **24 failed**. The official exact-population gate **25** and after-execution binder **26** were **skipped**; evidence upload **27 succeeded**. Independent Counter reconstruction does not change either skipped gate into a pass.

The complete decoded log is **1,165,540 UTF-8 bytes**, SHA256 `182b5b420cb2a1e89fad2c109f541a615adbabc11f62a441518a0cb204c94998`. Artifact **15276795998** is **313,336 bytes**, API digest `sha256:a4c4c07486675a86e641d39bc1fb2c4628e0bbdb6982e042a2a8c8c037ac8f09`. Its ZIP was not downloaded or inspected.

**Overall focused acceptance: FAIL. Full application qualification: NOT_QUALIFIED.** No refs or runs were modified.

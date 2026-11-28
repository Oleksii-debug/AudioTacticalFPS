# Actual 3ad5 repair validation — failed overall

This record concerns commit `3ad54b63b69312e6ec584b0d4fe95fa72bb1dbbd`, tree `11518b7321ec8e2b49a2533806b7257f95545502`, run **46173946747**, job **141068318537**, attempt **1**. The job completed with **failure at 2026-11-28T19:35:06Z**. The [complete JSON record](3ad5-repair-validation-observed-failure-20261128.json) retains every collection row, qualified runtime Counter, suite verdict and API step.

## Exact population observed

All **28 required selectors** collected successfully: **873 cases**, **523 class-qualified function keys**, **34 qualified owners**. All **662 tracked test blobs** match the frozen source tree. The reconstructed **82,158-byte JSONL** has SHA256 `759c726faf98e1c535ce38741a64122ea249849bf6f9d51724d79693d39d6042`, exactly matching the producer receipt.

The source execution started all **873 cases**. The full class-qualified Counter equals actual collection, with no unparsed markers. The observed result is **27 passing suites,1 failing suite;871 passed cases,2 failed,0 skipped**. The nested Counter SHA256 is `f6acc743fdcbe6a91b240a0e73cdbb7128aba043a992a91a8ea5f2ac3231b679`.

## Native and CI results actually observed

| Module | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| tests.audio.test_owned_audio_processes | 33 | 0 | 0 |
| tests.audio.test_windows_process | 46 | 0 | 0 |
| tests.audio.test_native_sapi | 53 | 0 | 0 |
| tests.packaging.test_ci_check | 65 | 0 | 0 |

The **46 Windows cases** retain15 historical cases and include19 normal member-settlement plus12 constructor/private-loader additions. The latter include the actual post-resume constructor failure and the source-bound private CI loader/cleanup regression. The65 CI cases preserve their existing identities and exercise the changed loader and same-owner settlement, including immediate descendant-handle checks. These are actual source results on3ad; they do not qualify later heads or the full installed population.

The retained resource module also passed all **68 cases** in this run. That observation does not qualify the different deterministic-clock fixture in3e7a or erase its separately recorded a0cc failure.

## Only two failures remain in this run

Both failures are in `tests.storage.test_canonical_common_backup`, whose outcome is **35 passed,2 failed**. The `no-pending-common` and `resumable-pending-common` cases expected muted=True after restoring a record that explicitly stores muted=False. Their old fixture remains in3ad.

The exact test correction is separately source-reviewed in `d5ccb054a65a56df3a54912d9baf2f1ce7ea08c5` and included in5a01. This run does not execute or qualify that later fixture.

## Gates and retained artifact identity

The before-execution binder printed PASS for **2,195 tracked files** and **498 installed package files**, with receipt SHA256 `1f5062e2f8d2494c0dea9ade7faa9714793b0f2640217928397b721539b1706a`. Its strict source/installed identity checks are producer evidence; this record does not independently read the full receipt maps from the archive.

Source step **24 failed**. The official exact-population gate **25** and after-execution binder **26** were **skipped**; upload **27 succeeded**. Independent Counter reconstruction does not convert those skipped gates into passes.

The complete decoded log is **1,201,535 UTF-8 bytes**, SHA256 `350430549f6f68a3cd7fd03fb74bdf22f2a2a69e32047994061a1468106a6044`. Artifact **15278315077** is **317,813 bytes**, API digest `sha256:9676c7dfcc7e31b016762faa0f7077e3d821f746d47a77fb8c784c4b479e97e2`. Its ZIP was not downloaded or inspected.

**Focused overall acceptance: FAIL. Full application qualification: NOT_QUALIFIED.** No source ref or run was modified, and no PASS is transferred to5a01/3e7a.

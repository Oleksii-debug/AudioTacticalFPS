# Actual da87 repair validation — failed

This record concerns commit `da8793c4a44f477efa560e9b1bf851fbb153cf39`, tree `986736c61fa52ae006bae6e9c53059e075bc2b3c`, run **46164741779**, job **141039666924**, attempt **1**. The job completed with **failure at 2026-11-28T18:26:05Z**. See [the complete JSON record](da87-repair-validation-observed-failure-20261128.json) for every collection row, runtime Counter, suite verdict and API step.

## Actual collection and execution

Collection succeeded for all **25 required selectors**: **733 cases**, **412 class-qualified function keys**, **26 qualified owners**. Its source/run/attempt, plan digest and 662-file inventory bindings match the frozen plan. The reconstructed **66,268-byte JSONL** has SHA256 `535d6eb2c5e7fc16583d01a9defb3dd3a47ba7558ddd33542fe27b438cc3cb71`, exactly matching the producer receipt. Collection itself executes no test bodies.

The subsequent source test step executed all **733 case starts**. Its complete class-qualified Counter equals the actual collection Counter, with no unparsed markers. The outcome is **23 passing suites and 2 failing suites: 726 passed cases, 7 failed, 0 skipped**.

| Failing module | Passed | Failed | Observed boundary |
| --- | ---: | ---: | --- |
| tests.audio.test_owned_audio_processes | 28 | 5 | Three original retained descendant handles were unsignaled at the first zero-time check; two speech variants raised WinError 32 during owned input-file cleanup. |
| tests.storage.test_canonical_common_backup | 35 | 2 | Two variants expected muted=True although the archived canonical preferences explicitly store False. |

## Failure limits

The three immediate descendant observations are `normal-exit-ffmpeg`, `cancel-ffmpeg` and `cancel-identity`. Each used its original captured creation identity and exact owned Job membership, then the same retained handle at return; the observed wait result was **258**. Both speech variants raised while removing `stdin.bin`. These are current da87 observations, not proof of the earlier efca failures' causes and not qualification of the later a0cc/3ad cleanup source.

The passive preference fixture repair is separately recorded in source-only component `d5ccb054a65a56df3a54912d9baf2f1ce7ea08c5`. It preserves the archived boolean and empty voice identities. It has not executed in this run.

## Gate status and retained evidence

The before-execution payload binding, collection and preceding prerequisites succeeded. Source execution failed at step **24**. The official exact-population gate at step **25** and after-execution payload binding at step **26** were therefore **skipped**. Independent Counter reconstruction does not turn either skipped gate into a pass. Evidence upload at step **27** succeeded.

The complete decoded job log is **1,204,266 UTF-8 bytes**, SHA256 `1a497d51fc0923879c1b5637caae2ab535ec32657b209c7f4099fbdf4c055264`. Artifact **15276055052** is **315,189 bytes**, API digest `sha256:5a7e76fc579549777a7a52289b38d088a842640405f2b37c015935aaf48555db`. Its ZIP contents were not downloaded or inspected for this record.

**Focused runtime acceptance: FAIL. Full application qualification: NOT_QUALIFIED.** Every observation remains bound to the historical source above. No refs or runs were changed.

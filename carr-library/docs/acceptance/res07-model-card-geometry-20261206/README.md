# Fixed native model-card geometry comparison

## Scope and status

The pinned-source diagnosis is **DONE**. Preparation of this one controlled
comparison is **DONE** after 47 portable contract tests passed. Native execution
is **NOT_RUN**. This branch is separate from the public product owner and is not
a product-source or model-quality acceptance claim.

The historical baseline is commit
`07d807fad20965958076eddedc4fa6321eb0ffc9`, original run
[47443975540](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47443975540).
The source review, primary URLs, Git blobs and original byte hashes are retained
in `pinned-source-review.json`. No adapter/tensor/finalization defect was proven.
The independently recommended streaming geometry remains a hypothesis, with no
claim that it recovers FEO072.

## One actual comparison, when activated

Reuse `.github/workflows/res07-native-diarization.yml` on the sole explicit
execution branch `res07/fourth-speaker-diagnostic-geometry-20261206-5df`.
Only a push to that branch is admitted; there is no pull-request, callable or
manual-dispatch trigger. Publishing preparation on
`res07/geometry-preparation-20261206-5df` does not activate this workflow.
The activation owner must check that the reviewed head has not already run.
No activation is part of this preparation receipt.

The fixed single Windows 2022 job checks out its exact event SHA, runs the
existing 32 native-runner and 7 diagnostic contracts plus the 8 new geometry
contracts, materializes the pinned public pack once, then executes exactly:

1. `first-default`: original first 30 seconds, unchanged `v3-offline` preset.
2. `first-model-card`: identical first crop, fixed model-card geometry.
3. `second-default`: original second 30 seconds, unchanged `v3-offline` preset.
4. `second-model-card`: identical second crop, fixed model-card geometry.

All four cases run serially in the same job with the same pinned v0.3.1 CPU
runtime and Q8 GGUF model, two numerical threads, separate independently verified
pack copies, original 300-second per-invocation budget, original owned-process
cleanup and unchanged scoring. The workflow retains one evidence artifact even
on failure. Native stderr, RTTM, exact invocation, reference, scores, per-case
receipts and the comparison receipt remain separate original files.

The candidate replaces `--preset v3-offline` with this closed argument vector:

```text
--diar-spkcache 264 --diar-fifo 40 --diar-chunk 340
--diar-update-period 300 --diar-lc 1 --diar-rc 40
```

No `--preset`, `--diar-preset` or `--offline` is present in candidate argv.
The pinned CLI otherwise discards individual geometry values when a preset is
nonempty, regardless of argument order. Left context 1 explicitly preserves the
baseline; the model card does not specify that field. All default segmentation
thresholds, edge pads and duration filters remain unchanged.

Each `native-invocation.json` records the exact child argv, sanitized environment,
working directory, pack manifest hash and geometry resolved from pinned source.
It labels that geometry `PINNED_SOURCE_RESOLUTION`, because the original CLI does
not emit a native resolved-geometry trace. No C ABI hook is added or executed.

## Identity and interpretation

The model-card SHA-256 is checked before preparing the four comparison copies:
`5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd`.
The original model/runtime/fixture acquisition, byte pinning, cropping, reference
derivation and admission prefix of `native_diarization_probe.py` remains exactly
27,824 bytes, SHA-256
`7e650a3cab578bbde9376cad9ec4418d8cf6fdc4bff39065cd150fa7f93d728d`.
Seven scoring/observation source blobs are checked against the historical source
by the new contract module. The exact FEO072 reference intervals stay
26.750–27.110 and 28.370–28.740 seconds.

`status: PASS` means that a process completed and its observation was admitted.
DER and per-speaker diagnostics remain measured outcomes. In every case,
`quality_gate: NOT_DEFINED`, `acceptance: NOT_CERTIFIED`, and the existing general,
Ukrainian and listening limitations remain. The original missing-fourth-speaker
result is not replaced or relabeled.

## Portable validation

`test_native_diarization_probe.py`: 32 PASS.
`test_fourth_speaker_diagnostic.py`: 7 PASS.
`test_fourth_speaker_geometry.py`: 8 PASS.

The retained local logs and receipt describe synthetic process doubles only; no
native inference or model download was performed during portable validation.
The new tests cover unchanged baseline argv, absent candidate preset, exact
geometry/default thresholds, both identical crop/reference pairs, four independent
model copies, sanitized actual invocation receipts, semantic plan tampering,
wrong model-card rejection, historical scorer pins, and the sole push trigger.

# RES-07: bounded raw-probability preparation

**DONE: isolated preparation and 28 synthetic contracts. Native probability observation: NOT_RUN.**

The first actual Windows workflow attempt, [47596704853](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47596704853), stopped in synthetic preflight before model preparation or inference. Its original job log and metadata are retained in `failed-preflight-47596704853/`. The narrow fixture correction below is qualified locally; this receipt does not turn the failed Windows attempt into a pass.

This diagnostic addresses the existing unresolved FEO072 miss in the first public AMI crop. The original geometry comparison is retained at [4bfe6fe2](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/4bfe6fe2881b7e01788c9fafd96b31705adaa6f2/carr-library/docs/acceptance/res07-model-card-geometry-20261206/actual-47594212053): both streaming configurations produced three hypothesis speakers for four references, with FEO072 at 0 / 730 ms. Their aggregate DER was 28.0352178% and 24.2354032%. These facts do not establish why the fourth identity was lost.

## The one controlled observation

The prepared workflow has one Windows job and exactly two serial model calls: first-default and first-model-card. Both use the same first 30-second crop, eight-channel Q8 model, v0.3.1 CPU DLL, reference, defaults and scoring controls already admitted in the original comparison. The second crop is neither prepared nor executed here.

The stable upstream C ABI exposes the needed evidence without replacing or rebuilding the admitted native runtime:

- [Header](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/include/nemo_speech/diar.h), Git blob `b9291e417cda28fb98cfe08816f4ed257800dc6e`.
- [Implementation](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/src/asr/c_api.cpp), Git blob `184d0cc1174e8e2d7005b1838239c132f0521458`.
- [Official C ABI example](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/examples/diarize_file.cpp), Git blob `3f68fa025a88125bf151d287698ea364e1133750`.
- [CLI-equivalent one-push path](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/src/asr/diar/diarizer.cpp), Git blob `610812c872a507b847f609906e65b0a5cab6ec33`.
- [Default segmentation implementation](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/src/asr/diar/diar_pipeline.cpp), Git blob `4b3b11065b72f7396f9775ba31a48b596703c75c`, and [default constants](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/src/asr/diar/diar_pipeline.h), Git blob `70b24bcd254af145a1290c521ffe0b6894e3cf60`.

The exact pinned upstream tree contains a C++ C ABI example but no reusable Python diarization binding. The prepared small ctypes binding follows that ABI, with natural x64 alignment, 56-byte model configuration, 24-byte segments, exact integer/pointer return types, and model lifetime extending past stream close.

The child converts the existing PCM16 integers by exactly `/ 32768.0`, feeds all 480,000 mono 16 kHz samples in **one push**, then finishes. This reproduces the pinned CLI's frontend call boundary; the official example's independent 160 ms slicing is not introduced. CPU is explicit (`gpu=-1`), and left context is explicitly 1 in both cases. The default C ABI configuration selects `v3-offline`; the candidate uses no preset and explicitly sets cache 264, FIFO 40, chunk 340, update 300, LC 1 and RC 40. The C ABI applies explicit overrides after presets; this differs from the CLI precedence and is handled deliberately.

## Evidence captured before segmentation

After `finish`, the child records the actual frame count, retained frame start, model channel capacity and seconds per frame. It copies and durably publishes the complete frame-major float32 matrix **before the first default-segment query**. It requires the admitted eight-channel, 10 ms output metadata, no compacted prefix, finite probabilities in [0, 1], and at most 4,096 frames. It does not clip probabilities, select only a winning channel, remap speaker IDs, or discard the native tail.

The retained outputs are:

- `frame-probabilities.f32le`: exact copied native float32 values, with a SHA-256 identity.
- `frame-probabilities.json`: observed dimensions, cadence, before/after-finish counts, raw identity, ABI fields, source-derived geometry, runtime version and pinned inputs.
- `native-segments.json`: full native double-precision segment endpoints and 1-based speaker IDs, using a NULL segmentation configuration.
- `hypothesis.rttm`: the original Windows RTTM formatting, including CRLF wire bytes.
- `segmentation-stages.json`: deterministic read-only replay of the exact native defaults, retaining every channel's hysteresis intervals, padded intervals, merged intervals, retained intervals and dropped intervals.

The replay preserves binary32 onset/offset thresholds and binary64 timing. It uses strict `p > onset` and `p < offset`, onset/offset padding, gap merging before short-segment removal, and the original `< 0.296` gap and `>= 0.511` duration comparisons. It requires agreement with full-precision native segments within 1e-12 seconds, without depending on C++ equal-start sort order. That numerical replay comparison is separate from the **byte-exact** original RTTM control.

Both cases must reproduce the unchanged original CLI RTTM at actual source `610673729cb474cb51ad3206361a56168dce5e5a`. A mismatch refuses admission and retains the available raw originals. This prevents a different FFI configuration, frontend or runtime path from being mistaken for an explanation of the previous CLI result.

## What this can and cannot establish

For each native channel, the report observes the unchanged FEO072 windows 26.750–27.110 and 28.370–28.740 seconds. It records frame indices, probabilities and the effects of the unchanged default segmentation. These windows select data to inspect; they never assign a reference identity to a native channel.

An activated channel that loses its interval at a later recorded segmentation stage would show where that activity was removed. It would not by itself prove the channel belongs to FEO072. Activity on an already matched speaker channel is likewise not a recovered fourth identity. If the native matrix supplies no distinct usable activity under these defaults, the trace can establish that observation without claiming a model-internal cause. All eight complete channel timelines are kept so this can be assessed without selective slices.

This scope concerns only the two observed streaming profiles. The existing historical full-attention DER of 23.7314715% and the application's bounded full-attention mode remain separate evidence. The retained original review does not supply that mode's FEO072 per-speaker result, so this preparation makes no claim that every supported mode has the same miss.

Every receipt keeps `quality_gate: NOT_DEFINED` and `acceptance: NOT_CERTIFIED`. Process/admission PASS would not close the existing fourth-speaker quality criterion, establish general language quality, or qualify the final installed product.

## Ownership, resource limits and activation

The parent invokes the admitted DLL in an isolated Python child through the existing owned-process runner. Each native call keeps the 300-second timeout, 64 KiB pipe limits, 1 MiB output budget and 16-entry staging bound. The actual `sys.executable` image is blocked outbound and verified before and after the call; a rule for `nemo-speech.exe` is not accepted for a Python-hosted DLL. The workflow removes this rule in `finally` before its sole `always()` artifact upload.

Raw output is retained only after the child family is proven quiescent. Timeouts and native failures preserve any bounded, already-published trace. Pending cleanup is settled before reading it; an unsettled interruption never reads the output tree. Evidence-write errors cannot replace a primary native failure. The report distinguishes a not-started preflight, an attempted invocation, a returned but unaccepted child, and an admitted observation.

The workflow admits only a push to `res07/fourth-speaker-probabilities-20261206-5df`, with an exact event/ref check, exact source checkout and no PR, dispatch or workflow-call trigger. A preparation branch is inert. The reviewed activation plan is to create the new execution ref at existing `ba40e932…`, whose workflow still selects only the historical geometry branch, and then make one expected-head, non-forced push to the reviewed descendant. Only the root coordinator may perform that activation. No execution ref has been created or advanced by this preparation.

## Local validation and evidence repair

The actual command was:

```text
/workspace/scratch/ba4825f96049/qualification-runtime/bin/python -B -m unittest -v test_native_probability_probe
```

Run from `carr-library/scripts/qualification/res07`, it completed **28 tests, exit 0**. The original combined stdout/stderr and invocation receipt are retained under `local/`. These are synthetic ABI, ownership, failure, PCM, default-segmentation, exact-control, two-case preparation, plan-mutation and workflow-admission tests. No model was downloaded or executed by them. Historical geometry-specific workflow tests remain unchanged and are not represented as executed against this new route.

The first development invocation had one failing test with two failing subcases: the exact CLI-control hash test detected CRLF-to-LF translation in eight convenient Git text copies of the previous archive. The unmodified original ZIP and all score arithmetic were unaffected. Commit `4bfe6fe2881b7e01788c9fafd96b31705adaa6f2` restores those eight copies from raw captured bytes, without changing their original hash index. A complete Git-tree readback then matched **all 48 indexed files**, including the exact original ZIP blob `146ffa562449d73c7415c66bc647c72805a18081`. The hash guard was retained, and the new renderer preserves the original CRLF bytes.

## Actual Windows preflight and narrow fixture correction

Root seeded the inert execution ref at `4bfe6fe2…`, then made the single non-forced push to `5e10e7aa…` at 02:09:00 UTC. Run `47596704853`, attempt 1, job `145915270773`, executed the 28 synthetic cases: **19 passed, 3 failed, 6 errored**. All nine affected cases belong to `ProbabilityRunnerContracts` and fail at the existing ordinary/canonical-path guard before their mocked native call. Model preparation and actual observation were skipped. The artifact uploader explicitly reported no files; there was no probability artifact and no model execution.

This fixture constructed paths from an unresolved `TemporaryDirectory.name`; the existing preparation fixtures already resolve that owned root. An owned temporary-root alias reproduced exactly the same nine outcomes on Linux: 3 failures and 6 errors at the same guard. The correction resolves that owned root before constructing its work/evidence paths. It preserves the canonical-path guard, native module, workflow, every assertion and all 28 test IDs.

The same complete module then passed **28 / 28** with the alias still present, exit 0, in 0.651 seconds. The before/after commands and original logs are retained beside the Windows failure. The original decoded Windows log is 41,936 bytes, SHA-256 `3aced044e94d0de742776e667fc021f7aaff94c00f6ef017a55bf5fd11cf5f83`. It was captured once. This local correction proof is not a Windows native observation; a reviewed follow-up source execution is still required to obtain raw probabilities.

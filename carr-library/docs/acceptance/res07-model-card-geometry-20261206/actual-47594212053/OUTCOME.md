# RES-07: fixed model-card geometry comparison — actual original outcome

## Status

**DONE: the one authorized four-case native comparison and original-byte analysis. The missing fourth-speaker criterion remains unresolved.**

The model-card geometry reduced aggregate diarization error on both unchanged 30-second public AMI crops. It did not recover FEO072: both first-crop configurations produced three hypothesis speakers for four reference speakers, with **0 / 730 ms** correctly attributed to FEO072. This is measured diagnostic evidence, not a quality certificate or a replacement for broader language, listening, or operational acceptance.

- Actual source: `610673729cb474cb51ad3206361a56168dce5e5a`.
- Original run: [47594212053](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47594212053), attempt 1; job `145907316276`; push event; run and job completed successfully.
- Original artifact: `15963672665`, 2,492,382 bytes, SHA-256 `7cf9a699d1be68fd19acd447a39c1efca93ac0b802a889bc5d2cfeca02092f2e`.
- Exactly one GitHub artifact capture. The retained ZIP has 75 distinct members, all with valid CRCs. `original-evidence.zip` is the unmodified captured archive, not a reconstruction.
- Every native case exited 0. Reports retain `quality_gate: NOT_DEFINED`, `acceptance: NOT_CERTIFIED`, and `MEASURED_SINGLE_PUBLIC_ENGLISH_CROP` scope.

## Measured results

DER is the original overlap-aware, zero-collar score: missed, false-alarm and confused speaker milliseconds divided by reference speaker milliseconds. The independent checker recomputed an optimal one-to-one global speaker mapping from the raw RTTMs and reproduced each original score and per-speaker recall.

| Fixed crop | Configuration | Hypothesis / reference speakers | Error / reference speaker ms | DER |
| --- | --- | --- | --- | --- |
| First 30 s | Retained `v3-offline` default | 3 / 4 | 6,050 / 21,580 | 28.0352178% |
| First 30 s | Model-card geometry | 3 / 4 | 5,230 / 21,580 | 24.2354032% |
| Second 30 s | Retained `v3-offline` default | 3 / 3 | 8,416 / 24,970 | 33.7044453% |
| Second 30 s | Model-card geometry | 3 / 3 | 5,989 / 24,970 | 23.9847817% |

The reductions are 3.7998146 and 9.7196636 percentage points respectively. They are results for these two crops only.

| Crop | Reference speaker | Reference ms | Default correct ms | Model-card correct ms | Default recall | Model-card recall |
| --- | --- | --- | --- | --- | --- | --- |
| First | FEO070 | 2,360 | 390 | 1,149 | 16.5254% | 48.6864% |
| First | **FEO072** | **730** | **0** | **0** | **0%** | **0%** |
| First | MEE071 | 18,030 | 15,344 | 15,344 | 85.1026% | 85.1026% |
| First | MEE073 | 460 | 260 | 460 | 56.5217% | 100% |
| Second | FEO070 | 13,970 | 13,277 | 13,277 | 95.0394% | 95.0394% |
| Second | MEE071 | 2,930 | 320 | 2,739 | 10.9215% | 93.4812% |
| Second | MEE073 | 8,070 | 6,405 | 6,395 | 79.3680% | 79.2441% |

The small 10 ms MEE073 decrease in the second crop is retained; not every per-speaker result improved.

FEO072's unchanged reference intervals are 26.750–27.110 and 28.370–28.740 seconds. The candidate has no hypothesis at the first interval. Its new 27.891–28.789 cue uses existing `speaker_2`, whose global match remains FEO070. Acoustic coverage of the second interval is therefore not a recovered fourth identity. No count, label, reference, threshold or scoring change was made to turn this miss into a pass.

## Controlled identities and configuration

Both crops used the same admitted upstream Windows CPU runtime v0.3.1 at `NVIDIA/NeMo-Speech.cpp@abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8`, and the same Q8 model at `nvidia/Nemotron-3-Diarization@f667ed73aee57d40cc39428eb768b4fd87a0a29e` (model SHA-256 `08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1`). Full original invocations, environment observations, runtime inventory and model identities are retained in the archive and readback files.

| Geometry field | Retained default | Model-card candidate |
| --- | --- | --- |
| Speaker cache | 264 | 264 |
| FIFO | 0 | 40 |
| Chunk | 264 | 340 |
| Update period | 188 | 300 |
| Left context | 1 | 1, explicitly retained |
| Right context | 1 | 40 |

The candidate omits `--preset` and `--offline`, because the pinned CLI applies preset values over individual geometry flags. It uses exactly `--diar-spkcache 264 --diar-fifo 40 --diar-chunk 340 --diar-update-period 300 --diar-lc 1 --diar-rc 40`. Segmentation remains unchanged: onset 0.641, offset 0.561, onset padding 0.229 s, offset padding 0.079 s, minimum on 0.511 s and minimum off 0.296 s. No segmentation override was passed. The pinned model card hash is `5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd`.

Both retained-default RTTMs, observations and score JSON files are byte-identical to the originals from run `47443975540`. All crop WAV, reference, model-card and license bytes remain unchanged. The pack manifests correctly change `source_commit` from historical `07d807fa…` to actual `61067372…`; full manifest bytes are consequently different. Their runtime, model, fixture and complete file inventory identities are unchanged. The case reports and invocations bind the actual new manifest hashes.

## Activation and verification record

Initial API branch creation at `292affa…` at 01:32:51 UTC produced no push run or check run through the root's retained pre-push observation at 01:39:38. It is recorded as `BRANCH_PREPARED_NATIVE_NOT_RUN`. The first actual push at 01:39:38 UTC advanced that same branch once, without force, to `61067372…`, whose only delta is one YAML comment in the selected workflow. All prepared Python, model, configuration, reference, scoring and test bytes stayed unchanged. The actual run was created at 01:39:42; the job ran from 01:39:44 to 01:40:46 UTC. There was no second activation, dispatch or retry.

The independent original-byte check completed with exit 0:

```text
python -B verify_geometry_rttm.py \
  --historical-evidence /workspace/scratch/40ce2d5a1198/private-preparation/quality-diagnostic-47443975540/original-evidence.zip
```

The checker was executed from the owned evidence directory, using the retained original ZIPs, not another native inference. `raw-rttm-consistency.json` is its actual output. The same originals received independent read-only review by the backup reviewer, who confirmed archive identity, unchanged baseline bytes, the sole manifest provenance difference, exact candidate arguments and the unresolved FEO072 mapping. No second artifact or log capture was made by that reviewer.

## Remaining bounded question

These RTTMs do not contain raw per-frame channel probabilities. They cannot establish whether the missing identity is absent in the native model output or removed/merged by subsequent segmentation. A separate, unactivated C ABI observation may expose that distinction using the already-admitted DLL, model and unchanged reference windows. No such model execution is represented by this receipt, and no public product source or release owner was changed by this comparison.

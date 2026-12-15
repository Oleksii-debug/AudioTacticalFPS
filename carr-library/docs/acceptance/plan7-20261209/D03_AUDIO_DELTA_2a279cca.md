# D03: bounded audio carry from 10fdc98 to 2a279cca

## Decision

**Scoped source carry PASS** for the two changed production audio files at `2a279cca2ba1187cf49119dbc857b2d52ac7e253`, tree `91d806622f0dd4fe5472eafd5937a6e922750a60`. This extends the preceding `D03_PLAYBACK_DELTA_10fd.md` only across these changes. The accepted historical manual full-episode executions keep their original af0/b240 source and platform attribution. No test suite, model, provider or native journey was rerun for this review.

Direct endpoint tree comparison finds **80 audio files: 78 unchanged and exactly two changed** from `10fdc98dc7242b8e5cd7027c5869db10e0a239ac`. The whole Studio file remains blob `5e89efafa77d64100db19b446ab05b7e8f0db022`. The production renderer and publication implementation remain unchanged in this interval. The earlier playback-path correction also remains intact.

| Changed file | 10fd blob | 2a blob | Actual qualifying source |
| --- | --- | --- | --- |
| `audio/book_batch.py` | `d530ad87a637fd8c74829a2df633b16bdde8a5aa` | `bde989a9c88efb44466753b4a6b4b1ced67fc4c8` | `185591cf862b859f2ccb5a67ef792eb3d37aca7a` |
| `audio/engines.py` | `221439f27eff8f0f334ed467331630ea1153df31` | `b8be804f1654580fd434c90bee715fd452596519` | `0e3daa6db0c599723291b8778472b80c2ed49904` |

Both target postimages exactly match their respective original qualification sources. This report does not extend an unchanged-whole-audio-tree claim.

## Book batch state and completed receipts

The book batch patch preserves `paused` as a recorded passive journal state. It still reports `verified_outputs=False`; a journal state does not become an output-verification receipt or execution permission. Missing managed project content still yields `unknown`.

At the end of a completed batch, the code no longer consults the invocation's pause/cancel callback. Thus an unavailable or stale Stop control cannot turn an already complete publication into a reported failure. Incomplete batches still consult and validate that callback, distinguish pause from cancel, and reject invalid actions. The source selection, approval, render/export results and stopping of subsequent work are otherwise unchanged.

I read both original job logs from [run 48323109882](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323109882). Each log explicitly checks out and asserts full source `185591cf862b859f2ccb5a67ef792eb3d37aca7a` and finishes the same four complete modules:

| Module | Passing cases per OS |
| --- | ---: |
| `test_res03_book_error_receipts.py` | 21 |
| `test_book_batch.py` | 31 |
| `test_res03_book_export_unicode.py` | 30 |
| `test_res03_book_admission.py` | 28 |
| **Total** | **110** |

Linux job **148370760050** and Windows job **148370760915** each have zero failures/skips and all pytest exits zero. The new cases cover passive paused/running/cancelled/failed/complete/unknown journals, a paused journal without its project, ten completed-batch callback combinations including a late Stop and a callback that would raise, both incomplete pause/cancel choices, and an invalid incomplete action. The existing actual render/resume/export regression also supplies a callback that fails if a completed retained batch consults it. Existing restore-without-live-engine, changed-output refusal, source-revocation and post-move recovery cases remain in the complete module.

## Owned Dordiai stream cleanup

Python syntax comparison confines the engines change to **`DordiaiVoicesEngine._stream`**. Every other top-level class/function is unchanged, including the complete `PiperEngine` and `VoiceRegistry`. The selected public Piper episode therefore retains its existing engine and dispatch implementation.

The changed stream preserves the original operation exception while still attempting both stopped stream cleanups. It records secondary cleanup failures as exception notes; when the protocol itself succeeded, a cleanup failure remains visible as a failure. It stops the owned native family before stream cleanup, attempts both joins and both closes independently, and refuses a still-live stream thread. It does not change model selection, request/PCM protocol, voice metadata, time limits, audio publication or the ordinary Piper route.

The actual source bridge is [run 48346818325](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48346818325), exact source `0e3daa6db0c599723291b8778472b80c2ed49904`. Windows job **148456080007** and Linux job **148456081531** each complete:

| Module | Passing cases per OS |
| --- | ---: |
| `test_native_stream_cleanup.py` | 19 |
| `test_dordiai_native_child.py` | 36 |
| `test_dordiai_discovery.py` | 22 |
| `test_owned_audio_processes.py` | 27 |
| **Total** | **104** |

Both original logs have zero failures/skips, zero pytest exits and all four required suites complete. I read the full new 19-case source module. Its worker, process-family termination, threads and pipes are actual owned synthetic-child resources; only the terminal cleanup failures are injected. It checks primary Stop/engine/timeout identity, either or both pipe failures, either join failure, runtime-error/interrupt after actual family stop, and successful publication. It asserts the child is quiescent, both streams and the diagnostic file are closed, both threads ended, and failed output/staging is absent. These are source regression results, with no voice-quality or new GUI/model inference claim.

## Qualification-script change is separately attributed

The episode qualifier itself changes from blob `6ad15513fddf7e9583f45d50643e474d871c10b3` to `d556663d940bc0f9ff2f697c15416bac75519acb`; its stem helper changes from `f0c40c348c64f12bb296df9cebca5582c0ac44d3` to `f5745b50fd90176bd4bb4ba238681ceaa2ef2075`. The import probe remains `89be2d37cf26da546a13938c1ff866ef2e08de59`.

I inspected the complete episode-script delta. It extends the explicitly authorized director route to three spoken roles, assigns the narrator a real third voice/center placement, checks dialogue pan and verifies per-voice call counts. The legacy/manual route retains its two-role choice; its alternate-take index uses the equivalent six-profile/two-role calculation. This is a material extension of the current qualification script. The historical b240 manual/shared-render receipt is not relabelled as execution of this new three-speaker script. Current directed acceptance remains with its own owner and receipt.

## Retained primary evidence

All four original decoded job logs and the exact endpoint map are retained under `audio2a-source/`. The independent `verification.json` records the full 78-file unchanged map, both changed blobs, current probe identities, syntax comparison and complete source-suite counts.

| Original job | SHA256 of retained decoded primary log |
| --- | --- |
| Linux book 148370760050 | `aed6c2f82e67a1ab291727021f319fb92a78368fc72b4ac779910f8bf9d43d29` |
| Windows book 148370760915 | `ba0669fd06312f5536a3f4b98510b14eb3c77fc108fd5a45b6f1c42ef20b09e0` |
| Windows stream 148456080007 | `e646328e5cae04eff054224dc90fe5f2983f3f1e191b0a0263e0af94c534a1b6` |
| Linux stream 148456081531 | `9e9c13117819769ea94cf8c75a298e30222032568296ee5b7e9da140974acca9` |

This carries the two audio changes for the accepted manual D03 scope. Other current research, backup-catalog, provider and preference changes retain their independently assigned acceptance boundaries.

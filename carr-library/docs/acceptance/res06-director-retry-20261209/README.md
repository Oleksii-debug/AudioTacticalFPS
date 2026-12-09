# Plan 3: typed Director native evidence and receiver review

Review date: 2026-12-09. Receiver: `f7ee4c9079ba7db3a6541bea8aea9c2bf295b85c`, tree `1cfb01053696e4a3712861c02596ba2b2ad0a2cf`, source-only integration PR [#3307](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3307).

## Decision

**This scoped evidence review is complete.** The existing native typed-Director journey has primary EN and UK success evidence on `acba9cd6ca27f87cc40ef9939b9365be1663efe4`. UK passed the one authorized failed-job recurrence check without a source or threshold change. A separate preceding native UK success on `cd6963c5f26923b6273a8d1849c017cfb17a4829` covers the receiver's current Assistant-dialog implementation. The source compatibility review below supports carrying this limited journey to the receiver identified above. It does not claim that the receiver itself was executed by these runs.

The original UK failure remains preserved. Its cause is **unresolved**, and no product fix is claimed. No speculative product or probe change was made. Original Plan 3 remains **OPEN**: these receipts do not provide a genuine extended multi-scene neural-generation scenario with measured continuity, separate hour-scale output streaming/resume qualification, independent music or finished-episode quality acceptance, physical hearing/keyboard acceptance, or manual NVDA acceptance. An original mandatory multihour neural-inference minimum has not been established.

## Exact execution evidence

| Case | Run / original job | Source | Outcome |
| --- | --- | --- | --- |
| Initial EN | [48408716608 / 148678077998](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408716608/job/148678077998) | `acba9cd6ca27f87cc40ef9939b9365be1663efe4` | PASS, 318 native checks, 19 speech assertions |
| Initial UK | [48408716608 / 148678077660](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408716608/job/148678077660) | same `acba9cd6` | FAIL after 59 checks: `Studio voice discovery settled` |
| One UK recurrence check | [48408716608 / 148699399014](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408716608/job/148699399014) | same `acba9cd6` | PASS, 318 native checks, 19 speech assertions |
| Preceding #3741 UK | [48408534356 / 148677411243](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408534356/job/148677411243) | `cd6963c5f26923b6273a8d1849c017cfb17a4829` | PASS, 318 native checks, 19 speech assertions |

The `acba9cd6` source tree is `4afc9c781e59c99f317d382e8c7f35d80fb18297`. The primary reports identify uninstalled source, Python 3.11.9, Windows 10.0.20348, wxPython 4.2.4 / wxWidgets 3.2.8, official portable NVDA 2026.3.2, and the unchanged eSpeak synthesizer. EN uses voice `en` / language `en-gb`; UK uses voice `uk` / language `uk`. The NVDA UI itself is English; the product UI and tested controls are locale-specific.

The native journey types an `audio.plan` request, requires explicit Run, confirms a planning-only durable job, opens two independent editable Studio copies, reads the plan, edits each copy, uses the actual Save/Discard/Cancel modal, reopens saved bytes, and confirms that the original source, original evidence and completed planning job are unchanged. No production audio artifact is published. Both successful locales report normal owned NVDA shutdown through the native main loop without forced termination. The source-receipt gate also reports 491 tests, zero failures/errors/skips; this is supporting contract evidence, separate from the 318 native checks.

The UK retry's captured WAV is 18,048,080 bytes, SHA256 `dcc62c8da65f68aad45f6e5cd2b429b2f212dc97f2e70a756de8c5674b7c4db5`. Its archive bytes, RIFF/WAVE header and receipt digest were independently read back. The WASAPI report records 2,796,050 nonzero samples and owned-resource cleanup. The report explicitly leaves `speaker_or_process_identity=NOT_ESTABLISHED` and physical hearing `NOT_RUN`; endpoint signal must not be relabeled as independent human listening or per-process audio attribution.

### Requested retry versus displayed job IDs

The only new requested action was `rerun_workflow_job(job_id=148678077660)`, the failed UK job. Afterwards the API displayed both UK job `148699399014` and EN job `148699401210` as successful. The latter was not counted as another independent EN execution.

Primary verification fetched the log for EN `148699401210` and compared it with original EN `148678077998`. The entire UTF-8 byte stream is identical: 352,348 bytes, SHA256 `ee5fd8b98bb0facf8dd0721b32dc6f8162b44cbf45af728446b03dcb13d08997`. Both contain the original timestamps 21:24:19 through 21:26:49 UTC, before the UK recurrence check. The artifact inventory retains `res06-director-nvda-en-1` and has no `en-2`. This supports reuse/presentation of the prior EN result. The public job-metadata endpoint was unavailable through the connector, so this review does not assert an undocumented scheduler mechanism or another actor's actions.

## Initial failure and recurrence result

Initial UK waited from 21:26:27.241 to 21:26:57.114 UTC and failed at the unchanged 30-second readiness predicate `script.IsEnabled`. It did not reach subsequent Studio editing/close checks. Prerequisite/source checks passed; failure cleanup closed the owned modals and owned NVDA/audio resources. The receipt does not contain the Studio worker stack, busy token or detailed control state at timeout. It cannot distinguish delayed enumeration, scheduling delay, or another transient GUI/control condition.

| Observed successful execution | First Studio readiness wait | Second wait |
| --- | ---: | ---: |
| Same-source initial EN | 12.10 s | 0.88 s |
| Same-source UK recurrence | 12.31 s | 0.87 s |
| Preceding #3741 UK | 13.99 s | 0.86 s |

The difference between cold and later opens makes cold voice enumeration or host scheduling a plausible hypothesis. It is not a proven root cause. Windows registry discovery includes sequential local SAPI/PowerShell enumeration; the source and predicate were unchanged for the successful recurrence. No timeout was increased, no warm-up was added, no branch was skipped and no readiness condition was weakened. No additional unchanged retry is warranted by this result. A future recurrence needs bounded state/thread diagnostics at the original failure, preserving the original gate.

## Compatibility with the exact receiver

All 316 product modules recorded by each primary report were located and compared with the receiver. For each tested source, 312 module files have identical SHA256; four imported module files differ. Imported status alone is not call-path proof, so the complete production deltas were also read. Per-file tested/current hashes, Git blobs and full changed-path lists are in `evidence.json`.

The core Studio implementation, voice registry, runtime settings, native Director probe, source-only workflow and directly used support helpers are unchanged across the tested source and receiver. Probe SHA256 is `bdcb2c0dbd15ec54cdb242c5292da985e71bb95e3b7bfdb146bd2e6d690144eb`; owned-support SHA256 is `de593da4ce40b964220d50d30ea2c6f5d4c1c26e81a7f3dd7157a32fa74dafa6`.

| Changed production path across the two evidence comparisons | Reviewed receiver effect | Relationship to this native journey |
| --- | --- | --- |
| `audio/book_plan.py` | Atomic newline handling and linear blank-line scanning for book splitting | The typed plan opens a fresh independent Studio controller with no book source reference; no book splitting is requested. |
| `audio/book_store.py` | Additional cancellation/guard checks during book review, quota and directory preparation | The two ordinary managed Studio copies do not execute BookStore save/review. |
| `ui/assistant_dialog.py` | #3741 binds draft-settings modal returns to their own review, job, revision and focus authority | The native journey does not open draft settings. The preceding #3741 native success additionally covers the exact current Assistant module. |
| `assistant/translation_state.py` | #3742 accepts historical canonical Qwen schema 7 using provider/model identity | The typed `audio.plan` journey does not create, resume or classify a translation job. This module is already identical in the `acba9cd6` successful evidence. |
| `ui/audio_markers.py` | Rejects callbacks after the marker modal has settled or hidden | Marker-editor entry point is not called by this journey. |
| `ui/audio_publication.py` | Rejects stale publication-option callbacks and makes construction cleanup bounded | Publication/export-options entry point is not called by this journey. |
| `ui/recording_dialog.py` | #3746 retires stale saved-recording previews when selected content or generation changes | The Director journey never opens saved recordings or starts their preview/use route. |

These are narrow dependency-impact findings. They support reuse for typed planning, independent Studio edit/readback and native Save/Discard/Cancel. They do not execute or accept unrelated book, translation, marker, publication or recording behavior. Later changes to these relevant boundaries require a fresh delta review; this document is bound to the receiver SHA above.

## Original Plan 3 boundaries

This work advances the native typed-Director subsection associated with D06-A and the native UI portion used by D06-C. It does not close either broader unit merely by adding a scoped receipt. Prior D05-A/music-source or actual-model receipts remain separate evidence; no expensive model run was repeated here.

The missing neural scope is a genuine extended multi-scene generation scenario with measured continuity, model identity, resource limits and Stop/resume. The [fresh original-requirement reconciliation at `9d27db2`](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/9d27db2ad38a0dbe3793e9c191ec2afc38656bec/carr-library/docs/release-control/evidence/res05-original-multiscene-requirements-20261209.json) does not establish a fixed 2–4-hour original-neural minimum. The original 1/3/10+ hour targets concern final output streaming/assembly and resume, a separate scope with its own historical evidence and source qualification. Existing 120-second Linux / 20-second Windows ACE-Step receipts use one unchanged score/prompt; they do not establish the missing multiple-scene scenario.

Independent music/episode quality, acceptance of the full finished episode across Director and manual routes, physical/manual accessibility and hearing, exact rights and whole-candidate qualification remain separate. Existing bounded actual-model receipts remain valid within their own scopes. No application build or installation, LLM inference or production synthesis occurred in this work. Their report fields remain `NOT_RUN`.

## Durable evidence package

`evidence.json` contains exact run/job/attempt/artifact identities, all archive digests, extracted receipt and log digests, byte counts, complete loaded-module hash comparisons, relevant native metrics and explicit exclusions. `primary/` contains the complete four result receipts and four raw job logs, compressed deterministically with gzip (`mtime=0`); decompression reproduces the recorded SHA256 exactly. The latest displayed EN job's identical log is referenced by its original stored byte stream and equality result.

| Original artifact | Bytes | SHA256 |
| --- | ---: | --- |
| [UK initial failure, 16337001504](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408716608/artifacts/16337001504) | 2,255,665 | `0873a7729b7a9f35d9b5454747adfbce6c2551d9c5fba08e3670038c59295e1e` |
| [EN original pass, 16337736056](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408716608/artifacts/16337736056) | 4,917,380 | `c7d6cebe291d00352f8a3e335b55132d90c185aa6f17427defcac7459210515a` |
| [UK recurrence pass, 16340490002](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408716608/artifacts/16340490002) | 5,037,547 | `18e8cde8a4ca2f8fa06183ff7559e70c9942f75bf929b6ec42468b56fd7e36b5` |
| [#3741 UK pass, 16337521057](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48408534356/artifacts/16337521057) | 4,897,342 | `63a16cd84b5c18a6e98fbd0a3d947f64df5b2ef9ab7479ab52a12364bafbea10` |

Every archive's SHA256 and ZIP CRC were checked, and each successful archive's captured WAV was read back against its receipt. Original full ZIPs remain alongside this review package in the session evidence directory. GitHub artifacts currently expire on 2026-12-16; the gzip primary receipts/logs in this package do not depend on those download URLs. The review does not include captured WAV payloads in the small durable package; their exact original archive identities and hashes are preserved.

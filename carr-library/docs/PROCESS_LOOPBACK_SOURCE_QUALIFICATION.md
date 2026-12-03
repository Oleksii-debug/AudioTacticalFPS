# Process-loopback portable source qualification

This source-only receiver selects prototype `d23ed76dbab260f94828386edebd861ec39928d3`, full tree `a10dcbf82fa7ef99e06bca6540903604e6febaeb`. It does not qualify a current installed application or claim actual Windows capture. The prototype is based on the historical `4a58ab651fa4231cac755df37c0d716364789f51` NVDA diagnostic source; its application and bootstrap trees remain unchanged.

## Complete selection

| Complete source module | Required methods |
| --- | ---: |
| `tests/ui/test_windows_process_loopback.py` | 17 |
| `tests/ui/test_windows_render_endpoints.py` | 27 |
| `tests/ui/test_windows_wasapi_capture.py` | 27 |
| `tests/ui/test_nvda_paired_audio.py` | 24 |
| **Total on each OS** | **95** |

The committed manifest identifies every class/method, each original test-module Git blob, and all nine complete files compiled before any test module is imported. The controller also compiles its own complete source without writing bytecode. The selected modules execute their real packet, WAV, COM-call layout and lifetime code against explicit native-boundary fixtures. Real Python threads, temporary files, completion events and WAV bytes support the ownership regressions. They do not load the real audio APIs or start NVDA.

The full existing endpoint, WASAPI and paired-worker modules are retained because the new helper directly reuses their code: target-finally settlement and thread-creation admission; native packet copying and release; exact format/sample accounting; WAV finalization; and preservation of the original zero-signal failure.

## Source gate

The fresh branch is `verification/res02-process-loopback-source-20261203`. Its sole new push receiver has two independent jobs: Ubuntu 24.04 with x64 CPython 3.11.18 and Windows 2022 with x64 CPython 3.11.9. These are the same explicit source interpreter versions used by the reviewed historical stdlib-only native-artifact contract receiver. Each job creates a new venv without pip or system site packages. No third-party package is installed.

The driver runs with `-I -B -X utf8`, refuses installed distributions and imported application packages, verifies independent control/source checkouts, checks complete source trees and a clean tracked/untracked/ignored inventory before and after, and requires exactly the 95 committed method identities. Every failure, error, skip, expected failure or unexpected success refuses acceptance. No test filtering, platform skip allowance or assertion change is introduced.

Original unittest stdout/stderr and the complete runner log remain in `unittest-original.log`; its byte count and SHA-256 are recorded. `qualification.json` preserves the exact source/control/runtime observations, compiled file hashes, full collected method inventory and result counts. A primary failure survives later log-close, final source observation or evidence-write failures. The controller prints the original source log and a separate `PROCESS_LOOPBACK_SOURCE_QUALIFICATION` JSON frame. Both files are uploaded even when the source step fails.

The source step is bounded at six minutes and each job at twelve minutes. The dedicated concurrency group does not cancel an in-progress run. There is no driver preparation, device activation, application build/install, native audio step, public model acquisition or private profile access.

## Receiver audit and limits

The audit records all 63 exact inherited workflow blobs and their complete literal event blocks. All 45 inherited push filters exclude the proposed branch; there is no inherited create or workflow_run receiver. No pull request is created. The new workflow invokes only pinned checkout/setup-python/upload-artifact actions, a fresh stdlib venv and this portable source controller. Branch and open-PR searches were both empty at the recorded audit time; publication requires a fresh check by the parent.

Source syntax, test execution and actual native behavior are NOT_RUN when this candidate is frozen. A later source PASS would establish these portable contracts only. The requested keyboard/say-all action, the resulting NVDA utterance, the owned process-loopback PCM interval and physical listening remain separate obligations. A callback-ready event or queued focus speech is not accepted as a keyboard-to-utterance witness. The earlier eCapture denial and all-zero endpoint-loopback failures remain original failures.

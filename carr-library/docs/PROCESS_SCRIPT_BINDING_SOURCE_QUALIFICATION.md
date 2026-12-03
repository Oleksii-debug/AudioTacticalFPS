# Source qualification for owned NVDA script, synth and PCM binding

## Immutable source and scope

The proposed receiver is bound only to source `efbd142c416006a77b68c1d00272035d01b27442`, full tree `0eac7b6f3e12835e24712041139e5dfd8f363e1d`. The application source remains `9207fb96499aad93f979c244e86d41a4e3c56dd0` and bootstrap remains `f0122ae5349f55ccf39137ca85961e230bfc2212`. This is the separate process-capture integration lineage, not a claim that the full current application is qualified.

The sole new branch trigger is `verification/res02-process-script-binding-source-20261203`. It runs one Windows/Linux matrix, with cancellation of an in-progress job disabled. There is no native step, driver preparation, application build/install, model acquisition, NVDA launch or device/privacy/trust change.

The eight integration paths are:

| Path | Git blob |
|---|---|
| carr-library/scripts/nvda_process_loopback_evidence.py | d9a875e7a053fed0b3567ec8b1a7f798745fa54c |
| carr-library/scripts/nvda_process_loopback_observer.py | f1d27784003b7f6a9f9b6489ae6ff4e39510b35c |
| carr-library/scripts/windows_nvda_process_loopback_smoke.py | 363c138285f858ac8faa0a611bd8c2e01ec3238e |
| carr-library/tests/ui/test_nvda_process_loopback_binding.py | e7b6412d95b50832500a77081109c8db39dc0322 |
| carr-library/docs/NVDA_PROCESS_SCRIPT_BINDING.md | 5b3511a71b461a955c48634a1d989a82fe4dbbf5 |
| carr-library/scripts/windows_process_loopback.py | e45a35f1337899a946733b181bd561dbbb159afd |
| carr-library/scripts/nvda_owned_process.py | 01eefc2062e6e5442ec9a4a65cb398c92cf5e9fc |
| carr-library/tests/ui/test_nvda_process_job_ownership.py | 18a07bd3b8462b9c20ec8673a488210c9b32191b |

## Complete source inventory

All 140 method identities remain unchanged. The four earlier 95-method source modules retain their exact blobs; the 32-method binding and 13-method JobProcess modules contain only the corrections to the actual invalid fixtures described below:

| Complete module under carr-library/tests/ui | Required methods |
|---|---:|
| test_windows_process_loopback.py | 17 |
| test_windows_render_endpoints.py | 27 |
| test_windows_wasapi_capture.py | 27 |
| test_nvda_paired_audio.py | 24 |
| test_nvda_process_loopback_binding.py | 32 |
| test_nvda_process_job_ownership.py | 13 |
| **Total per platform** | **140** |

The controller compiles all nineteen complete source/test files, plus itself, before importing any test module. It checks each test module's literal Git blob and requires exact complete class/method inventories. Failures, errors, skipped tests, expected failures, unexpected successes, missing methods and duplicate methods all refuse qualification. No platform-specific exclusion is admitted.

The unchanged 32 binding methods cover real Python execution-frame witnesses, exact gesture/context identities, say-all versus focus speech, synthesizer/index/done order, intervening cancellation/foreign speech, raw integer QPC and packet/WAV evidence, original source readers, passive callback error preservation, and owned child settlement. Native APIs are explicit source fixtures. The one real child is a test-owned standard-library Python process.

The 13 new methods cover the exact four-module private source graph, source and loaded-module substitution refusal, actual creation-time JobProcess handoff, exact owner/native fields and private-job membership, retained original-handle identity, lock release before COM callbacks, and descendant settlement after ordinary WM_QUIT. Real blocked Python worker/file fixtures exercise repeated interrupts and primary-error preservation. The native Win32 calls are explicit fixtures; these cases do not claim a native NVDA result.

The final shutdown cases require the current-session completion witness after every required transcript/source/base-plugin close. A valid stopped transcript plus a later cleanup failure cannot qualify. Original errors remain primary, pending-close failure cannot publish, and an existing/stale witness refuses.

## Interpreter, original logs and identity

The source matrix uses x64 CPython 3.11.18 on Ubuntu 24.04 and 3.11.9 on Windows 2022, matching the prior source95 control. Each job creates a fresh venv with no pip, third-party packages or system site packages. Every invocation uses `-I -B -X utf8`. This source-only runtime is separate from the actual portable NVDA Python runtime.

Controller and source use independent fresh checkouts. Before and after the complete gate, the driver checks literal commit/full tree/src/bootstrap identities and an empty Git inventory including ignored/untracked files. Original complete unittest output is written unchanged, hashed and printed in primary output. The complete `PROCESS_SCRIPT_BINDING_SOURCE_QUALIFICATION` JSON frame retains the source/runtime identities, complete method inventory, counts, original-log hash and first failure. Upload of the same evidence is optional and its actual outcome is printed separately as `PROCESS_SCRIPT_BINDING_ARTIFACT_RETENTION`; an artifact storage-quota error cannot change the source verdict or remove its primary receipt. Source execution and primary-output failures remain strict failures. First failures survive secondary output or cleanup failures.

The finite bounds remain twelve minutes per job, six minutes for the complete gate, thirty seconds per read-only Git query and eight MiB for the retained original unittest log.

## Primary source authority

The actual NVDA release tag resolves to commit [4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42](https://github.com/nvaccess/nvda/commit/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42), through annotated tag object `41a081d3b33c53ac4b3933d9a1ea36bd0ef799bb`. The reviewed script/readText/nextLine/manager chain and passive event APIs use these exact primary sources:

| Primary file | Git blob |
|---|---|
| [source/scriptHandler.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/scriptHandler.py) | 8312112e9ea990eed21ace26e70f94a9db0a2b22 |
| [source/globalCommands.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/globalCommands.py) | e3bb3088a95fd6501dc26f569fd996b1a0ae6a04 |
| [source/keyboardHandler.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/keyboardHandler.py) | e078e774330084b4ab58719cf5e8ad944de9f842 |
| [source/speech/sayAll.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/sayAll.py) | e2836df9fb029228e17b57b08cd06f3ac6e7620b |
| [source/speech/speechWithoutPauses.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/speechWithoutPauses.py) | 3c3b823931b4b04c70abe17bd4255e3e0b2a40eb |
| [source/speech/manager.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/manager.py) | d6da8a675b3a43d0d38e5540a8c69d7e4870ad2f |
| [source/speech/extensions.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/extensions.py) | 8bc601cbcc28ea0ee0ebffabea2f015e51b4cc1b |
| [source/speech/commands.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/commands.py) | af27cebb828af366cbe9182a621a2cebd37c64a7 |
| [source/synthDriverHandler.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/synthDriverHandler.py) | 2834808f401b38fee3a3b489f5b82edcc7f4ab74 |
| [source/synthDrivers/espeak.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/synthDrivers/espeak.py) | dc5181a6302df702e5f07c4ad312c183caa60409 |
| [source/globalPluginHandler.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/globalPluginHandler.py) | f4e3b34429829c1f4e3f945b0b64970d1f192b6a |

The global-plugin termination handler catches/logs plugin exceptions. Therefore a normal NVDA process exit and the stopped transcript alone are insufficient; the final integration requires its separate successful completion witness.

## Trigger review and result limits

All 63 inherited workflow blobs match the reviewed source95 lineage. Their complete event blocks and all 45 push receivers were checked against this new branch: none matches. No inherited create/workflow_run receiver exists. Fresh matching-ref and open-PR queries were empty at the recorded audit time; root must recheck before any publication.

The earlier 95/0/0 results from run 47216784686 remain attributed only to d23 and control9d5b. Source140 syntax/execution and every native result are **NOT_RUN** at this checkpoint. Even a later source140 PASS establishes portable source contracts only. Actual script-to-utterance/process-PCM observation, acoustic text identity, semantic listening, physical hearing and product-reader acceptance remain separate.

The original endpoint-render zero samples, refused eCapture activation, changed private-profile bytes and driver-cleanup failures are retained unchanged.

The earlier source127 control `82b5d2c3fc5237750dc2aabf0a4c3c7d3497ba27` remains unreferenced and unexecuted. The original source140 control was a five-file child of e327; its later actual failure remains recorded separately and is not transferred to this corrected source. The four first-party owner modules are compiled and retain their exact reviewed source identities: capture_types `a94b63e644f800b80b0cb507d52377c8416052bb`, cleanup `f73a023a1078cce32138bfe0d8ba88076f40da4c`, windows_job `64953a31f6949c9f85ff5a2c6426f6126715e473`, and capture_process `ab51ef39e38ef55577d4c631ef22f66b0cff67f8`.

## Actual fixture correction

Original control0e49 run47230536746 executed all140 on both platforms and failed with3 Linux errors and4 Windows errors. Complete original primaries, hash-matched original unittest logs and literal qualification frames remain in docs-only proof db80e65811a3303bb8bc4cd07eadeb99ad2c3f4c. Corrected source efbd142c416006a77b68c1d00272035d01b27442 changes two test modules and an audit only: shared actual module globals, explicit ctypes field restoration, and public saved-digest mutation refusal with always-closed reader. All production/observer/capture files, all140 methods and all verdict requirements remain unchanged. Corrected source execution and all native results remain NOT_RUN at this rebind.

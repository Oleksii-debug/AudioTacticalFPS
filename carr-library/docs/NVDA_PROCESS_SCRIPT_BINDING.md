# Owned NVDA script, synthesizer and process-audio observation

This separate source candidate connects an actual NVDA keyboard/say-all invocation to original synthesizer notifications and complete WASAPI process-loopback packets. It adds no production application code and has no native workflow or published receiver.

## Current status

- The unchanged process-capture prototype is d23ed76dbab260f94828386edebd861ec39928d3.
- Its existing four complete portable modules passed 95/0/0 on both Windows and Linux in run 47216784686, control 9d5b6fd253670e36eee3bdbd2f0f4dac4eb86295.
- The new binding, passive observer, caller and complete new test module have not been parsed or executed. The new module currently contains 32 portable methods. This source draft does not inherit the earlier 95 results.
- Native script/synth/process capture, acoustic text identity, semantic listening, physical hearing and product-reader acceptance remain NOT_RUN or NOT_ESTABLISHED.
- Original endpoint-render zero samples, refused eCapture activation, changed private-profile bytes and driver-cleanup failures remain unchanged. Their evidence is not reclassified.

## Actual execution evidence

The private NVDA package subscribes to documented passive extension actions. It does not replace a script, gesture handler, speech manager or synthesizer.

For a selected queued sentence, the observer walks the live Python frames using the actual function/code/global objects imported by the pinned NVDA process. The required chain is:

1. scriptHandler.executeScript with the actual bound GlobalCommands instance and KeyboardInputGesture.
2. GlobalCommands.script_sayAll with desktop NVDA+DownArrow.
3. _SayAllHandler.readText with the actual active handler, CARET and startedFromScript=True.
4. _TextReader.nextLine with the same handler.
5. SpeechManager.speak at pre_speechQueued.

It retains no live stack, gesture or reader object in the event stream. The event records code hashes, frame depths, original gesture fields and a process-local reader identity. The original queue must contain the freshly generated eight-word marker and the actual selected reader's nested line callback. FocusLossCancellableSpeechCommand cannot qualify.

The later pre_synthSpeak sequence must contain the same marker, exact current eSpeak instance and original index commands. The actual final index and same-instance done notification must follow. Any intervening speech cancellation, other text, foreign redacted text or unknown audible/callback command refuses the binding. The selected reader's control-only stop callback may be retained without being treated as another audible utterance.

## Code and file origins

The five selected NVDA functions record their concrete module file, loader origin, code filename and marshaled code SHA256. The containing actual file, including a zipimport archive where applicable, must reside under the admitted portable NVDA directory. Its original open reader, identity and SHA256 are retained and checked again.

The host caller retains the original official installer, actual NVDA image, copied passive package, source helpers and independently observed runtime-origin readers until the process/capture owners settle. It consumes the existing same-run official portable-NVDA receipt and existing admitted render route. It performs no preparer, installer, driver, default-route, microphone-privacy or trust-store action.

The official asset remains:

- release: nvaccess/nvda release-2026.3.2
- file: nvda_2026.3.2.exe
- bytes: 70215952
- SHA256: daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e

The selected source APIs are checked against that release's primary source:

| Primary file | Git blob |
|---|---|
| source/scriptHandler.py | 8312112e9ea990eed21ace26e70f94a9db0a2b22 |
| source/globalCommands.py | e3bb3088a95fd6501dc26f569fd996b1a0ae6a04 |
| source/keyboardHandler.py | e078e774330084b4ab58719cf5e8ad944de9f842 |
| source/speech/sayAll.py | e2836df9fb029228e17b57b08cd06f3ac6e7620b |
| source/speech/manager.py | d6da8a675b3a43d0d38e5540a8c69d7e4870ad2f |
| source/speech/extensions.py | 8bc601cbcc28ea0ee0ebffabea2f015e51b4cc1b |
| source/speech/commands.py | af27cebb828af366cbe9182a621a2cebd37c64a7 |
| source/synthDriverHandler.py | 2834808f401b38fee3a3b489f5b82edcc7f4ab74 |
| source/synthDrivers/espeak.py | dc5181a6302df702e5f07c4ad312c183caa60409 |
| source/setup.py | 5899590b58da4f7a5e145764f26e300820d1f7e3 |
| pyproject.toml | cae99101d18dc8afe35762aee15240580edfeb76 |

NVDA pins py2exe 0.14.2.0. Its actual ZipExtensionImporter delegates ordinary Python modules to zipimport; the corresponding primary zipextimporter.py at py2exe/py2exe v0.14.2.0 is a2586565bb828dd8b29f133b1774a8d04eb53fb0. The observer records the runtime's actual origin rather than inventing a particular archive filename or compiled-code hash.

## Clocks and original audio

Both the host's keyboard dispatch and NVDA's passive callbacks call QueryPerformanceCounter/QueryPerformanceFrequency directly. Original signed-64 tick values and frequencies are emitted as decimal strings. GetBuffer's original unsigned-64 QPC100ns and device positions remain Python integers in the complete native report.

The verifier uses integer floor/ceiling conversion from raw QPC to 100ns. It never aligns Python 3.11 monotonic/GetTickCount64 with NVDA 3.13 monotonic/QPC. Packet admission conservatively includes one 100ns quantization unit on each side and rounds packet duration upwards.

The original WAV must exactly match the unchanged capture format: 44100 Hz, stereo signed PCM16, four bytes per frame. The verifier checks the complete WAV header, original whole-WAV/payload hashes, every original packet payload hash, sample counts, peaks and complete aggregates. At least ten complete non-silent, flag-zero packets must fall entirely inside the actual pre-synth/done interval. Timestamp-error, silence, aggregate-only or out-of-interval observations cannot supply those packets.

This establishes machine evidence of owned process audio during the selected script/synth interval. It does not recognize the spoken words or establish semantic listening, physical hearing or product-reader accessibility.

## Caller and failure evidence

The caller creates one new private profile with the desktop NVDA key layout, real eSpeak at fixed rate 50 and the already admitted literal output route. It records the actual critical configuration before and after. Both complete INI byte strings are preserved, including any NVDA normalization; this new probe does not alter the earlier endpoint probe's exact-profile guard or its recorded failure.

A fixed native wx edit contains one new, punctuated synthetic sentence. The caller verifies actual foreground window/PID and caret zero, sends real extended Insert+Down and observes a complete actual script/synth sequence. Keyboard requests, original QPC windows, all speech/cancellation evidence and original PCM remain separate fields.

A failed action remains the primary failure while the bounded native capture finishes retaining its original packet report. All process/callback/COM/reader scopes remain owned until settlement. The original stopped row is not a late-cleanup receipt: NVDA catches and logs plugin termination errors. A separate current-session completion witness is published only after the transcript stream, every retained runtime reader and base-plugin termination complete successfully. The pending witness must close successfully before atomic no-replace hard-link publication. Its final name, same-process/session/source fields and complete original-transcript byte/hash inventory are mandatory before interval admission. Original pending bytes are retained on publication failure. The new private profile, original transcript and WAV are retained for review; no cleanup removes them early. A normal owned-PID WM_QUIT is attempted. The native integration now launches through the exact first-party creation-time Windows job and requires positive whole-family settlement after normal shutdown as well as failure. The compatibility Popen capture API remains available, but it is not used by this native caller.

Before any later native receiver is considered, the new complete source module and its relevant complete predecessor contracts must execute under a reviewed immutable source-first control. No workflow, source result or native acceptance is claimed by this checkpoint.


## Separate process-family ownership correction

The exact release source exposes a real descendant lifetime: core.py calls NVDAHelper.initialize before its minimal-mode sound guard. NVDAHelper creates cross-architecture nvdaHelperRemoteLoader.exe processes with CreateProcessAsUser. Their loader waits for inherited stdin EOF and then runs injection termination. A parent process exit is not a descendant completion witness; notably this release's terminate() explicitly waits AMD64/ARM64 helpers but does not explicitly wait its X86 helper.

These primary files are pinned to [NVDA commit 4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42](https://github.com/nvaccess/nvda/commit/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42):

| Primary path | Git blob |
|---|---|
| [source/core.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/core.py) | bf0778725212c642547668a80bcd447d25ba78b4 |
| [source/NVDAHelper/__init__.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/NVDAHelper/__init__.py) | ace57a276ea6326e9a8dfbde06b0949d8834e83c |
| [nvdaHelper/remoteLoader/loader.cpp](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/nvdaHelper/remoteLoader/loader.cpp) | eae56a95bdb18b454e175a8d80c9fd1c6987bc5d |
| [source/NVDAState.py](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/NVDAState.py) | 81b27520aef6862baf0a7a4de929f5a151d78c9f |

The source graph retains the existing first-party modules unchanged:

| Source path | Git blob |
|---|---|
| src/carr_library/audio/capture_types.py | a94b63e644f800b80b0cb507d52377c8416052bb |
| src/carr_library/audio/cleanup.py | f73a023a1078cce32138bfe0d8ba88076f40da4c |
| src/carr_library/audio/windows_job.py | 64953a31f6949c9f85ff5a2c6426f6126715e473 |
| src/carr_library/audio/capture_process.py | ab51ef39e38ef55577d4c631ef22f66b0cff67f8 |

nvda_owned_process.py verifies those complete Git blobs and executes only their authenticated bytes in a closed private namespace. It does not import an ambient application package or add a source directory to sys.path. The caller retains those same files through capture and family settlement.

The new capture_owned_job_process entry point accepts only the exact loaded JobProcess. It checks the original native hProcess/PID and private-job membership under the owner's existing cleanup lock, duplicates only a non-inheritable query/synchronize handle, and releases the lock before COM activation or caller callbacks. Image and creation-time checks remain unchanged. It does not adopt a PID, impersonate Popen, close the caller's native job, or assign a running process after launch.

The caller uses the existing start_owned_process. Its Windows JobProcess installs the JOB_LIST attribute during CreateProcessW, with no breakaway allowance. Microsoft's [job-object documentation](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) describes default child-job inheritance and nested-job accounting; the actual shared owner checks each retained native member's membership and waits for completion. A termination request or empty accounting value alone is insufficient.

After controlled WM_QUIT, stop_job_and_retain always calls the existing stop_owned_process and requires its positive family witness, closed private job/original leader handles and no retained member handles. It retains every enclosing reader/profile scope across pending cleanup and repeated interrupts, preserving the original failure. No host policy is released by this caller.

All 127 earlier source methods remain byte-identical. A separate complete 13-method module adds fixed-source graph, wrong-owner/closed-handle, native membership/identity, unchanged Popen refusal, actual COM adapter lock release, complete WAV, first-error and delayed-descendant settlement contracts. The latter drives the unchanged native JobProcess cleanup over explicit Win32 boundaries and the actual CleanupOwner/thread/event protocol while a real source reader stays open. These are portable source contracts, not actual native descendant or audio observations. The intended complete gate is now 140 methods; syntax, execution and all native outcomes remain NOT_RUN at this source checkpoint.

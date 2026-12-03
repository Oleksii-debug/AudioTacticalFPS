# Owned NVDA process-loopback prototype

Status: **source prototype; parsing, portable execution and native capture NOT_RUN**. This candidate changes no existing endpoint observer, endpoint capture, driver preparation, NVDA profile, privacy setting, route, or workflow.

## Exact scope and evidence

The original 4a58 render attempt retained 430 packets / 206,400 frames with zero payload samples and no SILENT flags, despite nonzero owned-session and endpoint meters. Those original failures remain unchanged. This separate process-loopback path may observe audio rendered by our owned NVDA process and its descendants; it cannot retroactively turn endpoint capture into a pass.

Microsoft documents process-loopback capture as independent of a physical endpoint. The sample and process-mode/activation-parameter documentation require build 20348 or newer; the original host actually reported 10.0.20348. The generic activation-function page contains a different 20438 wording. Successful activation still has to be measured on the actual host.

Primary sources:

- [Application loopback audio capture](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/).
- [PROCESS_LOOPBACK_MODE](https://learn.microsoft.com/en-us/windows/win32/api/audioclientactivationparams/ne-audioclientactivationparams-process_loopback_mode).
- [AUDIOCLIENT_PROCESS_LOOPBACK_PARAMS](https://learn.microsoft.com/en-us/windows/win32/api/audioclientactivationparams/ns-audioclientactivationparams-audioclient_process_loopback_params).
- [ActivateAudioInterfaceAsync](https://learn.microsoft.com/en-us/windows/win32/api/mmdeviceapi/nf-mmdeviceapi-activateaudiointerfaceasync).
- [IActivateAudioInterfaceCompletionHandler](https://learn.microsoft.com/en-us/windows/win32/api/mmdeviceapi/nn-mmdeviceapi-iactivateaudiointerfacecompletionhandler).
- [GetActivateResult](https://learn.microsoft.com/en-us/windows/win32/api/mmdeviceapi/nf-mmdeviceapi-iactivateaudiointerfaceasyncoperation-getactivateresult).
- [CoCreateFreeThreadedMarshaler](https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-cocreatefreethreadedmarshaler).

Exact primary bytes inspected: Windows-classic-samples LoopbackCapture.cpp Git blob 6a71de5081100ed12a0309725cea7bfa610e9ad5 and LoopbackCapture.h 936856c12f70caa2182b9be164a7216361c8817f; win32metadata audioclientactivationparams.h 75a87e654fafc13add57150adb4ebaa23c333e9e and mmdeviceapi.h 2fe4436bad47e3a6b8700186a2af7528eaced617.

## API and authority

The API is capture_owned_process(owned_popen, expected_executable, new_wav_path, seconds=20.0, max_bytes=16777216, on_ready=...). It accepts the actual caller-owned NVDA Popen. No arbitrary-PID CLI is provided. The caller must retain its existing validated runtime, profile, source receipt and process ownership throughout the call.

A fresh MTA worker duplicates only that Popen's existing process handle, with SYNCHRONIZE and QUERY_LIMITED_INFORMATION. It checks live PID, actual executable path and creation FILETIME before, during and after capture. It never calls OpenProcess on another PID and cannot terminate a process. PID reuse, process death and changed image/Popen identity refuse capture. The duplicate remains open through native cleanup.

Activation uses literal VAD\Process_Loopback and only INCLUDE_TARGET_PROCESS_TREE=0. Exclude mode is unavailable. The 12-byte activation structure is carried in the x64 24-byte VT_BLOB PROPVARIANT. Initialization matches the public sample: PCM16, stereo, 44,100Hz, shared LOOPBACK + EVENTCALLBACK + AUTOCONVERTPCM, zero buffer duration and periodicity. The fixed format is recorded explicitly; it is not reported as an observed endpoint mix format.

## Async and native lifetime

The completion handler implements IUnknown reference counting and delegates IID_IMarshal to an actually aggregated free-threaded marshaler. Callback state is locked. GetActivateResult runs only after the callback event; the callback itself touches no audio interface and grants no authority from a PID.

The worker retains parameter buffers, completion handler, asynchronous operation, audio interfaces, event and duplicated NVDA handle. A deadline or repeated interruption records failure and retains ownership until callback completion and external COM references settle. Native references release on their owning worker; its target-finally event precedes caller scope release. Inert Python callback/vtable storage remains for diagnostic process lifetime to cover the final native Release return, bounded to eight attempts per process. This is not a claim of guaranteed cleanup after every platform fault.

The script reuses existing packet-copy/MixFormat/WAV primitives from 4a58 windows_wasapi_capture.py, blob 9f8a37310458c2b0846955a6af77548690075b71, and the existing target-finally retained-thread helpers from windows_render_endpoints.py, blob 53fffef44caca7c03bfa88fec66dacea8bc58d78. Original endpoint contracts and failure statuses are untouched.

## Signal and gesture evidence stay distinct

Packet bytes, flags, uint64 device/QPC positions, sample counts and hashes are retained. Zero samples and only SILENT packets still fail. Existing signal threshold and whole-packet bounds are unchanged. No silence substitution occurs beyond the existing documented SILENT handling. Host monotonic and packet QPC clocks preserve their actual origins; GetTickCount64 and QPC epochs are not equated.

The optional readiness action runs once on the caller thread after capture starts. Its host-clock interval is recorded, but it is explicitly **not proof of NVDA script execution or utterance identity**. A later native receiver must independently bind the requested keyboard/say-all action to the actual NVDA script and later utterance/PCM interval. A queued FocusLossCancellableSpeechCommand or focus announcement alone is insufficient. PROCESS_AUDIO_CAPTURED covers nonzero audio from the owned process tree, not physical hearing, semantic speech verification, endpoint acceptance, or overall NVDA acceptance.

## Portable contracts and next gate

The complete new test_windows_process_loopback.py module has 17 methods. They exercise real ctypes vtables at synthetic native boundaries, retained handle observations, positive/negative activation HRESULTs, actual worker/callback threads and real files held beyond a deadline, external COM references after completion, repeated interrupts, actual WAV finalization/hash checks, zero-sample refusal, malformed/overbound packets, uint64 preservation, changed target refusal, and caller-action lifetime/copy isolation.

These contracts are not native audio evidence and have not been executed in this source checkpoint. No receiver or workflow is added; no app build/install, driver attempt or native capture ran. Root review and a strict complete source gate precede any separately scoped native process-loopback experiment.

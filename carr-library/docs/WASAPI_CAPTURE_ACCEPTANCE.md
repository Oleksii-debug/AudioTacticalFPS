# Explicit-endpoint WASAPI capture for acceptance

This helper records the stream delivered by Windows WASAPI loopback for one
explicit render endpoint ID. It is an acceptance adapter, not application audio
routing or a driver installer. It uses the Python standard library and Windows
COM APIs; it adds no application dependency.

## What it records

The receiver obtains the supplied ID with IMMDeviceEnumerator.GetDevice,
requires the returned ID to match exactly, and checks that the device remains
active and is a render endpoint. It initializes IAudioClient in shared mode with
AUDCLNT_STREAMFLAGS_LOOPBACK, then reads actual IAudioCaptureClient packets.
It never asks for the default endpoint and never changes the selected device,
volume, Windows policy, driver, synthesizer or NVDA WavePlayer implementation.

The exact GetMixFormat descriptor is retained as hexadecimal bytes and a
SHA-256 digest. The WAV retains those format bytes, channel mask and valid-bit
description. Supported formats are bounded PCM and IEEE float, including their
WAVEFORMATEXTENSIBLE forms. Unsupported formats, inconsistent frame sizes,
non-finite floating-point samples and invalid PCM padding fail admission.

Non-silent packet bytes are copied unchanged. For packets explicitly marked
AUDCLNT_BUFFERFLAGS_SILENT, the contents are undefined by Windows, so the helper
writes format-correct silence without reading that pointer. In particular,
unsigned 8-bit PCM silence is 128. Such packets cannot count as signal.

The receipt records every delivered packet's frame count, flags, device
position, 100-nanosecond QPC timestamp, sample digest and signal measurements.
Discontinuity and timestamp-error flags are retained and counted; they are not
silently cleared or treated as a continuous wall-clock recording. The WAV
contains delivered packets in order and does not invent samples for periods
when the endpoint supplies no packet. A successful capture requires at least
one nonzero sample and one packet whose normalized peak reaches 0.00001.

WASAPI loopback is the endpoint's mixed output. This evidence alone does not
establish which process or speaker produced it, intelligible NVDA speech, or
physical loudspeaker/headphone output. NVDA acceptance must separately bind its
owned process, selected endpoint, transcript and workflow. Physical hearing and
manual screen-reader acceptance remain NOT_RUN.

## Invocation

From carr-library, using the existing Windows dependency interpreter:

~~~text
python -I -B scripts/windows_wasapi_capture.py --endpoint-id "<exact IMMDevice ID>" --output "<new-path>/render.wav" --report "<new-path>/capture.json" --ready "<new-path>/ready.json" --seconds 30 --max-bytes 33554432
~~~

Output parent directories must already exist. Output, report and optional ready
paths must be distinct and new; existing files and links are never replaced.
The ready file is written only after the explicit endpoint, exact format, owned
WAV and started capture are established. It is not a PASS receipt. The caller
may start the real renderer only after that signal. The report is PASS only
after real non-silent capture, final endpoint/format checks, owned cleanup and
exact WAV readback have all completed.

Outside Windows, the CLI exits 77, writes a NOT_RUN report and creates no audio
file. Failure exits 1 and retains available partial evidence. The helper does
not supply a synthetic substitute for unavailable Windows capture.

A same-process owner can use the context adapter while its actual product
workflow runs:

~~~python
from scripts.windows_wasapi_capture import WasapiLoopbackCapture

with WasapiLoopbackCapture(endpoint_id, new_wav_path, seconds=120) as receiver:
    run_the_actual_owned_product_and_nvda_flow()
capture_receipt = receiver.evidence()
~~~

The context starts a dedicated worker and keeps all COM calls, buffer releases
and apartment cleanup on that thread. Leaving the context requests stop and
waits for owned cleanup. Expiry of its duration bound before the owner requests
stop is a failure. Accessing evidence before the worker finishes is refused.
The synchronous capture_endpoint function is also available for an owner that
already supplies its own worker and stop event.

## Bounds and ownership

The maximum recording interval is 180 seconds; the maximum admitted audio
payload is 64 MiB; an individual packet is bounded to 8 MiB and the packet
inventory to 65,536 entries. No packet is truncated to make the capture pass.
The native buffer is checked against a two-second frame allowance. Endpoint
identity, state, direction and exact mix-format bytes are checked before
capture, every quarter second while recording, and at completion. Native
device invalidation and other HRESULT errors fail immediately.

Each successful GetBuffer is paired with ReleaseBuffer on the same owning
thread, including refused-packet and copy-failure paths. A refused packet is
released with zero frames read. SILENT packets are released with their complete
frame count. An empty-buffer success owns no packet and is not released.
Only this receiver's audio client is stopped; only references acquired by this
receiver and its own COM initialization are released.

The WAV is created exclusively. Its final header, bounded payload hash, length
and padding are read back using the same owned file handle before close. Cleanup
errors prevent success even when non-silent samples were captured.

A native COM call or driver can hang outside Python's polling loop. Therefore a
qualification runner must also supply an outer deadline and own the helper
process. The context has a 15-second readiness wait and 10-second join bounds;
a worker that cannot finish cleanup reports NOT_COMPLETE and must not become
accepted evidence. The helper never terminates an unrelated process or closes
another component's handle to force a positive result.

## Verification status

The complete portable contract module is
tests/ui/test_windows_wasapi_capture.py. Its synthetic COM boundary fixtures
exercise the actual packet adapter, exact output bytes, refusal before unsafe
reads, ReleaseBuffer pairing, reverse-order COM cleanup after a Stop failure,
format and endpoint changes, finite limits and truthful non-Windows admission.
Those fixtures never claim actual native capture.

Actual Windows endpoint capture, actual rendered tone/voice, NVDA, and manual
or physical hearing require separate real execution. No such PASS is inferred
from portable contracts or a source review.

## Primary API references

The implementation follows these Microsoft contracts:

- [Loopback recording](https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording)
  describes shared-mode capture of a render endpoint's mixed output.
- [IMMDeviceEnumerator.GetDevice](https://learn.microsoft.com/en-us/windows/win32/api/mmdeviceapi/nf-mmdeviceapi-immdeviceenumerator-getdevice)
  binds an explicit endpoint ID and transfers one counted interface reference.
- [IAudioClient.GetMixFormat](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-getmixformat)
  defines the negotiated descriptor and the caller's CoTaskMemFree obligation.
- [IAudioCaptureClient.GetBuffer](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer)
  defines packet frames, flags, positions and timestamps.
- [IAudioCaptureClient.ReleaseBuffer](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-releasebuffer)
  requires consuming the whole packet or zero frames.
- [_AUDCLNT_BUFFERFLAGS](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/ne-audioclient-_audclnt_bufferflags)
  defines silent, discontinuity and timestamp-error semantics.

Interface UUIDs, vtable order and fixed-width argument types were checked against
Microsoft's SDK header snapshots on 2026-12-03:

- [Audioclient.h](https://github.com/microsoft/win32metadata/blob/main/generation/WinSDK/RecompiledIdlHeaders/um/Audioclient.h),
  Git blob e93bcfd8f3bb3db63903a5451e96fb61d35a433d.
- [mmdeviceapi.h](https://github.com/microsoft/win32metadata/blob/main/generation/WinSDK/RecompiledIdlHeaders/um/mmdeviceapi.h),
  Git blob 2fe4436bad47e3a6b8700186a2af7528eaced617.

# Original packet and clock review

This read-only child retrieves the same fixed 4a58 failed archive. It adds no native invocation, driver operation, model, application installation, privacy change, or replacement audio. The first collector's complete original-byte proof is commit 60b340c50d584defc6f71fcacbf03274e18ec7ce.

## Observed facts before the packet extraction

The original render core reports 430 packets, 206,400 frames, 1,651,200 payload bytes, zero nonzero samples, zero SILENT packets, one DISCONTINUITY and zero TIMESTAMP_ERROR packets. An independent SHA256 calculation over exactly 1,651,200 zero bytes produces the original payload digest:

0bdb28ca85ba56c0c5569ead5940c2503ec8a210a9e1053a99ff32b9662a65b9

The original mix descriptor is 48kHz, two-channel, 32-bit IEEE float, eight bytes per frame, valid bits 32, mask 3. Exact raw descriptor:

feff020080bb000000dc05000800200016002000030000000300000000001000800000aa00389b71

The actual capture implementation, blob 9f8a37310458c2b0846955a6af77548690075b71, obtains the packet pointer through IAudioCaptureClient::GetBuffer, copies frames * block_align bytes before ReleaseBuffer, and hashes and writes those same bytes. Its signal decoder observes the bytes without changing them. The only synthetic silence branch requires the native SILENT flag. Thus neither the float decoder nor its signal threshold explains the retained all-zero payload.

Both IAudioClient activation and session/endpoint diagnostics use the same held IMMDevice. Its exact ID is re-read before capture, at bounded intervals, and after capture. The original selected render ID is:

{0.0.0.00000000}.{bcb1e5ae-6dbd-44f8-9d3c-f110cb1884aa}

The endpoint master level is 0.9999989867210388 and unmuted in all six observations. The PID5076 single-process session master level is 1 and unmuted in all six. Endpoint peak and session peak are separate pre-endpoint-volume observations; both become nonzero while captured sample values remain zero. A positive meter does not establish an audible utterance or a specific post-processing route.

## Complete original packet extraction

The old collector retained the whole authenticated report but omitted its packet array from stdout. This child prints every original packet dictionary, with original integer positions, original flags, float peak, nonzero count and payload hash. It validates both finite complete inventories before printing any packet, checks their aggregate counters, and prints original top-level timing/keyboard/NVDA fields without arithmetic or cross-clock alignment.

The fixed original report has 430 render packets and zero capture packets. The general extraction bound is 512 per stream and 2KiB per complete packet JSON record. The archive and report byte/hash pins, full ZIP CRC checks, before/after source and Actions identities, original failure admission, original bytes and all ten existing contracts remain unchanged. Two new inert contracts exercise lossless ordered emission, large exact integer preservation, missing clock fields, distinct clock origins and bounded/aggregate refusal before any emission. New parsing and execution are NOT_RUN at freeze.

## Clock and meter limits

The host CPython3.11 time.monotonic implementation uses GetTickCount64. NVDA's observed Python3.13.17 time.monotonic_ns implementation uses QueryPerformanceCounter. WASAPI supplies packet QPC positions in 100ns units. This collector does not assume a common epoch between these values and does not numerically align them. It preserves missing clock operands rather than fabricating them.

Primary source:
- CPython v3.11.18 Python/pytime.c, blob f4f112feae4720fa4a1ec5a7f1535244c74c5715: https://github.com/python/cpython/blob/v3.11.18/Python/pytime.c
- CPython v3.13.17 Python/pytime.c, blob f56246b1055b2d9dfea7584f16ea778dc65a3d66: https://github.com/python/cpython/blob/v3.13.17/Python/pytime.c
- GetBuffer pointer, same-thread ownership, packet flags and 100ns QPC units: https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer
- Endpoint meters observe pre-volume levels: https://learn.microsoft.com/en-us/windows/win32/api/endpointvolume/nn-endpointvolume-iaudiometerinformation
- WASAPI loopback may use a hardware loopback pin or the audio engine copy: https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording

No original observation establishes which internal driver/engine route supplied the zero buffer. That remains a limit, not a diagnosed driver cause. The original source-bound queued focus announcement also remains distinct from proof that the requested keyboard gesture caused that utterance. Native/audio acceptance remains failed.

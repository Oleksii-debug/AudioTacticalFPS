# Complete original WASAPI packet evidence

Collector source 4d4d0c4c203fe4eed6489a86d1532c0e30e9bfb4 ran successfully in run47202421513/job144597384246. All twelve inert source contracts passed with zero failures or skips. Its original primary is 294,550 UTF8 bytes, SHA2566c717ce844dccbedb13edb4ca585bf370eaaa3e6e70144ddd4d6db15d316a485.

This is read-only retrieval of the original failed native run47189461469/job144550578382, source4a58ab651fa4231cac755df37c0d716364789f51. No native audio, driver, profile, privacy, trust, model or application operation was repeated. Whole ZIP and all member CRCs were admitted; original and collector source/Actions identities match before and after. Earlier complete profile/log/removal originals remain under ../actual-8d/ in this proof lineage.

## Actual complete packet observations

All 430 original packet dictionaries are retained as literal printed JSON lines, including the original numeric decimal spellings. UInt64 fields were extracted to decimal strings before JSON parsing for analysis, and all position/time arithmetic used BigInt. The observed actual integers also independently satisfy exact JavaScript safe-integer roundtrip; the analysis did not rely on that coincidence.

- Every packet contains 480 frames and 3,840 bytes of 48kHz stereo float32 data.
- Every packet payload hash is a8eac8b0d3b1fde368813438dd5ba415a796fd6dd0a2a42fb6a5a2dfb2429576, independently equal to 3,840 zero bytes.
- Device positions advance continuously by480, from0 to205920, for206400 totalframes.
- Only packet0 has flags1 (DISCONTINUITY). All429 later flags are0. No packet has SILENT or TIMESTAMP_ERROR.
- QPC positions strictly increase. First6294743409, last6337633549, in100ns units. Adjacent increments range89272–110610 in those units; original values remain unchanged.
- Original NVDA queued-speech QPC is630754363700ns. On the documented common QPC basis it lies between packet128 (630753360200ns) and129 (630763358800ns). The original queue is about1.2800228seconds after the first packet timestamp, with approximately3seconds of packets afterward.

The QPC comparison is an inference from the actual observed NVDA Python3.13.17 source and Microsoft's GetBuffer contract. It does not align any CPython3.11 GetTickCount64 value to QPC, does not prove that the requested keyboard gesture caused the queued focus announcement, and does not prove the rendered utterance's identity.

## What this excludes and what remains unknown

The retained buffers span the actual queued speech and the original nonzero endpoint/session-meter observations. A capture that ended before the queue, a midstream packet gap, SILENT-flag substitution, the float decoder, or a signal threshold cannot explain the observed complete all-zero payload.

The exact capture code uses the same held IMMDevice for IAudioClient activation and endpoint/session measurements. The selected endpoint ID is independently checked before, during and after capture. The fixed-width arguments and capture/client/volume/session vtable slots match the independently read Microsoft headers. The packet pointer is copied before ReleaseBuffer; the copied bytes are hashed and written unchanged.

Endpoint and session controls remain separate observations: endpoint master0.9999989867210388/unmuted, PID5076 session master1/unmuted. Both meter classes become nonzero. Meters observe upstream levels and do not independently prove the driver's post-processing path or audible output. The exact cause inside the virtual endpoint/engine route is still UNESTABLISHED. No packet-copy, interface-slot or sample-conversion defect was confirmed by this review.

The original eCapture E_ACCESSDENIED, strict render ZERO_SAMPLES, changed-profile/topology refusals and residual service-key cleanup failure remain failures. This evidence does not justify changing privacy policy, trust, default routing, original capture guards or acceptance thresholds.

Primary API and exact source identities are listed in primary-api-checks.json. original-packets.jsonl and original-clock-fields.json contain original observations; analysis.json is explicitly derived arithmetic. Full original framing remains in collector.primary.log.

# Process-loopback capacity and bounded packet repair

Status: immutable candidate prepared for independent source review; no execution or publication is claimed.

## Observed failure

Actual predecessor run47247936831/job144755897083 passed source144, controller11 and prerequisite190. Its original native receipt proves CoInitializeEx, FTM creation, direct activation, GetActivateResult and activation result all succeeded; Windows actually queried IAgileObject and received the existing callback identity. The callback completed once and closed with zero references.

The next failure was the existing guard requiring GetBufferSize output in1..88200. Its HRESULT0 is established by the reached guard. The predecessor did not retain the raw output before that guard, so its actual value remains unknown. This repair does not invent that value. Complete originals are durable at285b75f525ac6db0308c914d3c6d59bb651a8480.

## Why the code path changes

GetBufferSize reports the engine's buffer capacity. It does not set the size that this application may allocate or copy. The generic IAudioClient documentation states that the actual buffer allocation may differ from the request; shared event-driven initialization uses duration0 and periodicity0:
https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-getbuffersize
https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclient-initialize

Microsoft's process-loopback sample queries and stores m_BufferFrames, then sizes transfers using GetNextPacketSize/GetBuffer packet frames. It does not size those transfers with m_BufferFrames:
https://github.com/microsoft/Windows-classic-samples/blob/434f6002bdf9cf9829406c3ff2b33387982d6168/Samples/ApplicationLoopback/cpp/LoopbackCapture.cpp
Exact cpp blob6a71de5081100ed12a0309725cea7bfa610e9ad5.

The candidate keeps the successful GetBufferSize requirement and records its exact HRESULT and raw UINT32 output. A separate process-specific packet adapter applies the existing two-second PCM limit directly to both announced and acquired frames. The endpoint WASAPI adapter is unchanged.

## Exact packet path

1. Query GetNextPacketSize. Zero returns no packet.
2. Before GetBuffer, require announced frames at most88200 and their bytes within the existing remaining output budget and8MiB packet ceiling.
3. Call GetBuffer. Preserve the existing BUFFER_EMPTY handling and zero-frame requirement.
4. Before any pointer read or silence allocation, require acquired frames in1..88200, valid status flags and acquired bytes within the existing remaining output budget and8MiB ceiling.
5. Copy exactly acquired frames times the fixed4-byte frame alignment, or generate only format-correct silence.
6. ReleaseBuffer in finally, with the exact consumed frame count on success and0 on failure. A release error cannot replace the earlier copy/validation error.

The fixed44100Hz stereo16-bit format means every application packet allocation/copy is at most352800bytes. The existing16MiB total output,30-second public maximum,current20-second caller, packet count, original PCM/QPC binding and cleanup requirements remain unchanged. Engine capacity0, capacity88201 or UINT32_MAX cannot enlarge any copied packet or output budget.

## Explicit original setup operands

The capture report gains native_stream_setup after owned cleanup, on both success and failure. It records requested share mode, stream flags, duration, periodicity and complete fixed format; actual Initialize and GetBufferSize HRESULTs; the raw capacity with an explicit result-validity flag; independent packet frame/byte limits; and native cleanup completion.

A diagnostic failure remains secondary to the original native failure. Existing activation/QI observations remain intact.

## Complete source and controller contracts

The product donor6fa8e7c60bc30d1502404d2931ab18161649d710 descends from exacte7b69570ea9918eccf299d1fee13e13457e464c3. A recursive tree comparison shows exactly two changed blobs: capture and its complete test module. Application src9207fb96499aad93f979c244e86d41a4e3c56dd0 and bootstrapf0122ae5349f55ccf39137ca85961e230bfc2212 remain unchanged.

All21 previous capture test methods and original module content are unchanged. Five added methods exercise actual ctypes vtables for raw engine capacities0,4410,88200,88201 and UINT32_MAX; announced/acquired limits before pointer access; remaining-byte exhaustion; original PCM, silence, empty packets and unsigned64-bit clocks; primary copy versus release errors; actual setup HRESULTs; and complete bounded WAV evidence.

The complete source gate becomes26+27+27+24+32+13 =149 methods with the same19 complete compile targets. The native controller grows to12 complete methods and re-admits exact stream setup operands, raw capacity type, fixed copy bounds, every original packet size and existing total byte/time limits. The unchanged190 prerequisite methods still precede preparation.

## Workflow and cleanup scope

The two literal proposed branch names appear in review.json. The complete65-workflow inventory is inherited from the reviewed51ee controller; the other63 blobs and trigger blocks are unchanged and match neither proposal. Only the corresponding source or native workflow matches each literal branch.

The original62-leaf inventory,6KiB chunk framing,16KiB maximum primary frame, ordinary signed preparation, positive whole-family closure and exact endpoint cleanup checks remain unchanged. The known service-key residue remains a separate failure. The preparer did not retain initial AudioSrv/AudioEndpointBuilder states, so these past originals cannot authorize stopping either service. No service stop or cleanup-policy change is part of this candidate.

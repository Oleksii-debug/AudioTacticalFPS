# Short NVDA paired audio diagnostic

This receiver investigates the actual all-zero WASAPI loopback packets retained
from the original 7ee run. It does not change the full reader/research acceptance
oracle, render routing, endpoint volume, driver latency, or the VBCABLE loopback
option. A completed diagnostic is not application NVDA or audio acceptance.

## Exact route admission

The existing current-run prerequisite validates the official NVDA asset, the
ordinary signed VBCABLE Pack46 archive and all four kernel/catalog checks before
installation. It retains the exact PnP/service/package/image owner and the
explicit `owned-speakers-v1` render selection. No default-device mutation is added.

The diagnostic observes active eRender and eCapture endpoints through the same
reviewed native topology/property walker. It requires two equal complete passes,
the exact prepared speaker, and exactly one active eCapture endpoint whose full
native adapter instance ID equals that prepared owner. Render and capture
topology-device IDs and connected-part IDs remain opaque and are retained
independently. Friendly names, numeric suffixes and enumeration order are unused.

Both actual VT_CLSID ContainerId values are retained and must agree. This is only
an additional check: the original observed system ContainerId
`00000000-0000-0000-ffff-ffffffffffff` is not unique device authority. The exact
adapter mapping and data flows supply the pairing basis. A missing, changed,
foreign, zero-match or ambiguous capture remains a refusal.

## Two independent native streams

The existing packet-copy/WAVEFORMAT/WAV core records both streams concurrently,
on two separately owned COM workers. The render stream uses shared WASAPI
LOOPBACK; eCapture uses shared flags 0. The ordinary render-only public factory
and its strict non-silent requirement stay unchanged.

A short fresh source contains eight nonce-derived ordinary words. A new owned
NVDA profile selects the literal prepared render ID and real eSpeak. The probe
sends actual extended Insert+Down from an asserted zero caret and requires a
fresh actual queued-speech record with the complete marker, exact native source,
process ID and control handle. Both captures must already be ready and remain
active across that observation. A three-second bounded rendering tail follows.

The original zero-signal exception is retained as FAIL. The diagnostic may label
its observation complete only after the stream completed, both actual native
and WAV close witnesses are positive, the original WAV hash matches, and no
secondary cleanup error exists. This distinguishes an observed zero stream from
a truncated, disconnected or unsettled capture without converting either to
audio PASS. Signal-bearing observations retain their original strict result.

The capture duration is at most 20 seconds and each raw stream at most 16 MiB.
Both workers are stopped before either is joined. A twelve-second cleanup
deadline records failure but retains every enclosing scope until both actual
workers settle; later settlement cannot erase that failure. Settlement requires
an independent completion event set by each actual target in its finally block,
after native cleanup; an interrupted CPython thread sentinel alone is insufficient.
The opt-in paired inventory follows the same retained-worker rule. A stuck native
call reaches only the outer CI process/job deadline and supplies no completion
claim.

A confirmed CPython 3.11 native thread-creation refusal is separately recorded
as NOT_ACQUIRED / NOT_STARTED. The guard requires the exact native RuntimeError,
an actual Thread with no permanent identity or started event, and no pending
handoff in the protected thread registry. It sets no completion event. An
interrupted or uncertain handoff still requires the target-finally witness,
even before Thread has recorded an identity. The original startup error remains
primary after any late settlement; the other actually acquired stream is stopped
and settled before scopes can close.

The complete paired topology and properties are re-observed after capture;
only the owned NVDA is shut down.
The normal preparer then performs its unchanged exact owned-device cleanup.
An unresolved owner or failed cleanup fails the workflow.

## Scope and receiver

Proposed branch: `verification/res02-nvda-paired-audio-20261203`.
Only `.github/workflows/res02-nvda-paired-audio.yml` accepts that push. No PR,
application wheel/build/install, default-route change, or unrelated workflow is
requested. The inherited 62 workflows retain their exact blobs.

The source gate runs all eight existing full NVDA/helper modules plus the new
20-case paired module: 186 planned unittest cases, zero allowed failures,
errors or skips. Both existing PowerShell modules remain 18 + 6 contracts.
Actual WDK validation and the same ordinary driver admission precede the
three-minute paired probe. The job has 35 minutes including dependencies and
owned cleanup. All source parsing, source execution and native execution of
this new diagnostic remain NOT_RUN at preparation time.

Artifacts retain complete original properties, packet hashes, WAVs, queued
transcript, source identities, prerequisite archive and signed-command receipts.
Stdout contains a bounded summary and transcript tail. DIAGNOSTIC_COMPLETED
means those observations and ownership boundaries completed; it never means
physical hearing, speaker identity, successful product UI, or a new qualified
audio backend.

## Primary basis

- VB-Audio's [official cable page](https://vb-audio.com/Cable/) describes playback
  CABLE Input forwarding to recording CABLE Output.
- Its [reference manual](https://vb-audio.com/Cable/VBCABLE_ReferenceManual.pdf)
  identifies two playback inputs, a recording input and the driver-managed
  loopback option. The actual current option/latency setting has not been read;
  no cause is inferred and no such setting is changed.
- The exact retained Pack46 INF is
  `review/vbcable-pack46-inf-observed-20261203/original-vbMmeCable64_win10.inf`
  (Git blob `10d69b63b7825225d65bf53cd55952ee01fbd125`).
  It declares separate render and capture topology interfaces on the same
  installed adapter. No interface suffix is parsed to select a device.
- Microsoft [loopback recording](https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording)
  distinguishes driver loopback pins from audio-engine copying.
- Microsoft [capturing a stream](https://learn.microsoft.com/en-us/windows/win32/coreaudio/capturing-a-stream)
  documents eCapture with shared flags 0 and the same GetBuffer/ReleaseBuffer
  ownership contract.
- Microsoft [device topology](https://learn.microsoft.com/en-us/windows/win32/coreaudio/device-topologies)
  and [GetDeviceIdConnectedTo](https://learn.microsoft.com/en-us/windows/win32/api/devicetopology/nf-devicetopology-iconnector-getdeviceidconnectedto)
  supply the exact adapter relationship.

- The retained-target completion witness accounts for CPython 3.11's
  [interrupted join sentinel handling](https://github.com/python/cpython/blob/v3.11.18/Lib/threading.py)
  (exact blob `29b8ec74651d0e92b66f436aaf644a17d773b01a`). A target-finally event,
  not the sentinel alone, guards release of the diagnostic's enclosing scopes.

- CPython 3.11.18's [native thread creation](https://github.com/python/cpython/blob/v3.11.18/Modules/_threadmodule.c)
  (exact blob `625e4e6e775db195c6fb2e4ddb244c36ae594dd6`) raises the exact
  creation RuntimeError only when no native thread was acquired. The reviewed
  3.11.9 and 3.11.18 Thread.start/limbo code is the same blob named above.

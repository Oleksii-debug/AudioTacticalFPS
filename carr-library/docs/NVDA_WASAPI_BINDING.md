# Owned NVDA render-endpoint binding

This source acceptance adapter changes only the disposable runner's fresh NVDA
profile. It does not change the Windows default endpoint, driver trust policy,
global routing, a synthesizer, or any user's settings.

The existing official-NVDA, pinned-driver, signature, healthy-device, DevCon,
run/attempt and source-origin checks remain required. The adapter accepts an
additional top-level runtime receipt field:

```json
{
  "render_capture": {
    "schema": 1,
    "backend": "wasapi-loopback",
    "endpoint": {
      "endpoint_id": "the exact opaque native render endpoint ID",
      "adapter_device_id": "the exact connected native topology node ID",
      "adapter_instance_id": "the exact already admitted owned PnP adapter ID",
      "state": 1,
      "data_flow": "eRender",
      "connector_count": 1
    }
  }
}
```

These example strings are descriptions, not admissible native evidence. The
actual row comes from `windows_render_endpoints.py`. Its adapter instance ID
must equal the one healthy owned device already in the admitted audio receipt.
Only absence of `render_capture` preserves the historical Scream UDP path.
A present malformed field, unknown backend, alias or partial row fails.

`nvda_render_capture.py` obtains a fresh complete topology observation before
opening capture and again after capture and owned COM/audio cleanup. Both rows
must match the complete receipt row literally. The observer owns its native
worker and leaves the UI thread's COM apartment unchanged. A timeout admits no
partial row and causes the owned probe to fail and exit.

Both reader and research probes write that exact endpoint ID as a safely quoted
`[audio] outputDevice` string in a newly created NVDA profile. Their passive
plugins read the actual NVDA configuration at startup and shutdown. They do not
write configuration, change speech, or intercept sample buffers. Both observed
settings must equal the selected ID.

NVDA's pinned ConfigObj loader enables interpolation for quoted strings too.
An ID containing its recognized `%(...)s` token is therefore rejected before
launch; it is never escaped, normalized or replaced. Ordinary percent signs,
backslashes, Unicode and representable literal punctuation remain unchanged.

The real WASAPI adapter captures the selected endpoint for at most 180 seconds
and 64 MiB, retaining its negotiated format, complete packet records, sample
counts, discontinuity flags and hashes. At least ten signal packets are required.
The WAV is read back against the completed native capture's byte count and hash.
The report retains both topology rows and the exact three helper hashes. A
later observation, WAV readback or cleanup failure fails the flow while keeping
the first error and recording additional cleanup notes.

The selection is evidence of configuration and of captured endpoint output.
NVDA's own native player may fall back to a default endpoint when opening its
preferred endpoint fails. This adapter does not call that configuration value
proof of actual routing, audio process identity or physical hearing. An empty
or silent selected endpoint fails. `speaker_or_process_identity` remains
`NOT_ESTABLISHED`; physical hearing and manual NVDA acceptance remain `NOT_RUN`.

## Source and native gates

The complete receipt, source-origin, owned-research, binding, WASAPI and endpoint
contract modules run without skips. Their fixtures stop at the native boundary;
passing these tests does not qualify Windows or NVDA. The source workflow also
requires the real reader and both research-language flows, signed prerequisite
preparation, actual native provider checks, endpoint-bound WAV evidence and
owned cleanup. The preparer must support the explicit `PythonExecutable`
argument and emit the complete endpoint receipt before that workflow can run.

The pinned upstream contract is NVDA `release-2026.3.2`:

- [audio.outputDevice configuration](https://github.com/nvaccess/nvda/blob/release-2026.3.2/source/config/configSpec.py)
- [unchanged normal WavePlayer](https://github.com/nvaccess/nvda/blob/release-2026.3.2/source/nvwave.py)
- [native MMDevice endpoint selection and fallback](https://github.com/nvaccess/nvda/blob/release-2026.3.2/nvdaHelper/local/wasapi.cpp)
- [NVDA ConfigManager profile loader](https://github.com/nvaccess/nvda/blob/release-2026.3.2/source/config/__init__.py)
- [Pinned ConfigObj quote and interpolation rules](https://github.com/DiffSK/configobj/blob/9c8a0a80c767bf8a3d6493ed01df6c351bddca42/src/configobj/__init__.py)

This document defines the acceptance contract. Actual Windows endpoint capture
and actual NVDA output remain `NOT_RUN` until the exact source is executed and
its genuine reports and audio artifacts are retained.

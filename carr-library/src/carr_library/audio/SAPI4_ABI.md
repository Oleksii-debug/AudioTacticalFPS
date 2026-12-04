# SAPI 4 Unicode ABI used by the isolated helper

The implementation in sapi4_worker.py is an original C# COM client. It includes
interface identifiers and layouts needed for interoperability, not a speech
engine, SDK redistributable, or another project's driver implementation.

## Primary API references

- Microsoft, [Requirements for Text-to-Speech Engines](https://learn.microsoft.com/en-us/windows/win32/lwef/requirements-for-text-to-speech-engines).
- Microsoft, [Accessing a Speech Engine in Your Code](https://learn.microsoft.com/en-us/windows/win32/lwef/accessing-a-speech-engine-in-your-code).
  The enumerated voice ModeID, engine ID, and installed COM class identity have
  different roles. This client selects only the exact reviewed ModeID.
- Microsoft, [MSG structure](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-msg).
  The x86 structure includes the trailing DWORD after POINT: 32 bytes in total.
- Microsoft, [CoCreateInstance](https://learn.microsoft.com/en-us/windows/win32/api/combaseapi/nf-combaseapi-cocreateinstance).
  The helper requests CLSCTX_INPROC_SERVER exclusively. A LocalServer32
  registration is not an admitted alternative.
- Nuance's publisher-maintained [SAPI 4 runtime support article](https://nuance.custhelp.com/app/answers/detail/a_id/3838/)
  identifies the original SPCHAPI runtime. The independently observed original
  spchapi.inf is 58,385 bytes with SHA-256
  91eab6288811f82b83da589a776242200faaa60d2d1f1b65e7de70a7659ca678.
  [Publisher metadata](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/f199c46c9193805ad930ed48558fb4f1d00b4fb2/carr-library/docs/acceptance/sapi4-publisher-inputs/7794a856/publisher-metadata.json)
  retains its exact bytes. Its registered interface
  and AudioDestFile identifiers corroborate the constants below.
  A runtime download is not a voice license.

The Unicode method order and fixed-width layouts were also cross-checked with
NV Access's current published SAPI 4 API declarations, file
source/_synthDrivers32/_sapi4.py, Git blob
810a05cb024c76776ddffb39c9776fec6fa6c57e.
The NVDA driver is GPL-licensed; its implementation was not copied.
TETYYS's MIT-licensed SAPI4 client (sapi4.cpp, Git blob
0a0376692265025682e91c42a61329242f93c942) independently demonstrates the
AudioDestFile COM destination. Its program and any voice binaries are not
included here.

## ABI contract

| Interface or class | Identifier |
| --- | --- |
| TTSEnumerator class | D67C0280-C743-11CD-80E5-00AA003E4B50 |
| ITTSEnumW | 6B837B20-4A47-101B-931A-00AA0047BA4F |
| ITTSCentralW | 28016060-4A47-101B-931A-00AA0047BA4F |
| ITTSAttributesW | 1287A280-4A47-101B-931A-00AA0047BA4F |
| ITTSNotifySinkW | C0FA8F40-4A46-101B-931A-00AA0047BA4F |
| ITTSBufNotifySink | E4963D40-C743-11CD-80E5-00AA003E4B50 |
| AudioDestFile class | D4623720-E4B9-11CF-8D56-00A0C9034A7E |
| IAudioFile | FD7C2320-3D6D-11B9-C000-FED6CBA3B1A9 |

The helper requires a real x86 Windows PE host and STA. SDATA is 8 bytes,
LANGUAGEW is 130 bytes, and TTSMODEINFOW is 2,800 bytes. The GUID passed to Select
is by value. TextData receives UTF-16 including its terminator, charset zero
and flags zero: the application does not opt into SAPI backslash tags or SSML.

A native ABI test compiles the exact client, exercises a posted Unicode Win32
thread message, traverses real x86 COM callable-wrapper vtables with sentinel
GUIDs/UTF-16 and guarded structure storage, and checks the callback slots.
Another test registers an ephemeral, uniquely owned LocalServer32 marker and
requires the production factory to refuse it without starting that process.

These checks do not qualify a real voice. A separately reviewed, licensed
engine is required for that claim. The application never downloads a legacy
engine or infers redistribution permission from a runtime signature.

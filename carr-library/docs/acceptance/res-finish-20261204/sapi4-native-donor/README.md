# SAPI 4 historical native ABI donor evidence

**DONE: independently re-read and retained historical native client ABI evidence.**
This packet qualifies the exact worker and ABI test bytes identified below. It
does not qualify the current composed product or an installed legacy voice.

Captured on 4 December 2026 at 23:23:55 Europe/Budapest (22:23:55 UTC). Original
GitHub timestamps, JSON response bodies, and decoded log line endings are kept.

## Primary Windows result

- [Run 47398598016, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47398598016): **SUCCESS**.
- [Job 145270624832](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47398598016/job/145270624832): **SUCCESS**, all **10 reported steps SUCCESS**.
- Exact source: `3e913adba6961b8860c74a884c20c37602dd2cda`.
- Exact tree: `91a2db2547a0aa37d8eb0437172e6ada9a10384f`.
- Windows Server 2022, runner image `20261129.381.1`, CPython 3.11.9 x64 controller; the tests execute the actual x86 Windows PowerShell/.NET worker.
- Strict result: **4 PASS, 0 FAIL, 0 SKIP, pytest exit 0**; one complete required module passed.
- **No Actions artifact exists for this run:** the retained artifacts response has `total_count: 0`. The primary execution evidence is the original job log and API receipts, not an artifact or a newly reconstructed test report.

The four complete cases are:

1. `test_actual_32bit_worker_layout_and_unicode_message_pump`: actual 32-bit pointer and structure sizes/offsets, interface identifiers and method order, and a posted Unicode Win32 message round trip.
2. `test_actual_x86_com_vtables_unicode_and_guid_by_value`: actual x86 COM callable-wrapper vtables using controlled stand-ins, Unicode text, by-value GUIDs, guarded structure storage, and callback slots.
3. `test_actual_x86_factory_never_activates_localserver32`: the production in-process-only factory refuses an independently owned LocalServer32 marker without starting it.
4. `test_clean_windows_runner_reports_missing_sapi4_without_substitution`: a clean runner reports the absent legacy runtime and produces no substitute WAV. This expected missing-runtime result is not successful voice synthesis.

## Exact donor relationship

The following blobs are identical in the native source, accepted #2095 head
`243f89b47e74cd640475ce43ae6f563d02d14123`, accepted #2113 merge
`b3e193f8b02ed7df7d2abfc680af7e7d7279a198`, accepted #2119 head
`53e03ac6d82dc4c8fcc4aaf14dff545b8c382bbe`, and current receiver
`b6dd110468706c96c3d5087a5c21640161f59ca8`:

| File | Git blob | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| `src/carr_library/audio/sapi4_worker.py` | `008c081fb26b1dc5f04bbfca1c720a47f2def54f` | 33902 | `ad285ff682fe1d33e929342997dde1571c0bccaa120cf5f1372b9adae80d2889` |
| `tests/packaging/test_sapi4_native_abi.py` | `f3255cecace78867b757a6ae3ad47dc79e5dac1f` | 15499 | `49116b42cc0790abed8914f56b195cbb8275e953e91ceed00620dd59dad59e45` |

The only change from the native source to #2095's accepted head is addition of
`.github/workflows/res02-sapi4-selective.yml`. Follow-up #2113 corrected the
unavailable-status regression and source selectors; #2119 added explicit
bilingual setup names and tests. Neither changed these worker/ABI blobs.

The original [#2095 acceptance](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2095#issuecomment-7421892710)
and [merge readback](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2095#issuecomment-7421925813)
corroborate that relationship. [#2119's acceptance](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2119#issuecomment-7424130557)
is a separate accessible-name contract result; it is not additional real-voice
or native assistive-technology qualification.

## Qualified boundaries and current status

The whole `sapi4.py` adapter and `model_manifest.py` also match the native donor.
The directly checked `_run`, `EngineUnavailable`, `verified_reader`,
`offline_environment`, `start_owned_process`, and `stop_owned_process`
definitions retain identical ASTs. This does **not** make the surrounding
execution context identical: canonical `VoiceRegistry`, unrelated storage
functions, `capture_process.run_process`, and the required-suite harness have
changed. `lineage.json` records that distinction.

**Current owner qualification remains PENDING.** The retained snapshot of
[run 47436660251](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47436660251)
has exact head `b6dd110468706c96c3d5087a5c21640161f59ca8`, tree
`2012a64eeaafffbed0d97313a1e314883dce2dec`, status `queued`, and no conclusion.
This historical result is evidence for review of the unchanged native client;
it is not a pass for that receiver, its complete installed package, or any
later merge. Current source receiving evidence is retained separately.

Real licensed SAPI 4 voice PCM, native user keyboard/NVDA operation, physical
listening, and voice quality remain **NOT_RUN**. No legacy runtime or voice was
installed by the historical ABI workflow. No current owner ZIP, whole-platform
FINAL, or distribution acceptance is claimed here.

## Retained files

- `job.log`: exact decoded original log text returned by the GitHub job-log connector, saved as UTF-8 without newline conversion; ANSI sequences remain.
- `run.json`: unchanged response body from `GET /repos/Oleksii-debug/AudioTacticalFPS/actions/runs/47398598016`.
- `jobs.json`: unchanged full job response body from `GET /repos/Oleksii-debug/AudioTacticalFPS/actions/runs/47398598016/jobs?filter=latest&per_page=100`; one job and all ten reported steps.
- `artifacts.json`: unchanged empty artifact-list response body for that run.
- `current-owner-run.json`: unchanged current receiver run response body at the recorded observation time.
- `native-abi-workflow.yml`: exact workflow Git blob from the native source.
- `lineage.json`: locally derived exact blob/size/SHA matrix, helper comparison, case IDs, and bounded statuses.
- `manifest.json`: exact bytes and SHA-256 of every other file in this packet; the manifest does not recursively hash itself.

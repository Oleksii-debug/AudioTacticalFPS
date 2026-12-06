# Actual child environment failure and narrow correction

Run 47597101016, attempt 1, exact source dba7b8e6dbb1c0d875f680b24aed8ed88ebeead3, passed the Windows synthetic preflight and prepared the pinned public assets. Both actual Python child processes then returned exit 1 at the existing Windows x64 CPU guard, before DLL loading or model creation. No probability matrix or native segmentation was produced. This is a harness failure, not a model-quality result.

The sole original artifact 15965088793 is retained byte-for-byte as original-evidence.zip (1428640 bytes, SHA256 f774983d4507b9b14fad90c939ebded1eb3f251959360245d96160ea421b00fd). All 39 unique members pass ZIP CRC; the member index binds the exact captured bytes. Readback files are copied as bytes, preserving their line endings. Root activation chronology and original run/job/artifact metadata are retained beside it.

The exact [CPython v3.11.9 platform.py](https://github.com/python/cpython/blob/v3.11.9/Lib/platform.py) uses the PROCESSOR_ARCHITEW6432 and PROCESSOR_ARCHITECTURE environment values for its Windows machine identification. The actual recorded child environment excluded both, although the parent had passed the same CPU guard. The correction forwards only those two existing values. It does not supply a guessed architecture or bypass x64, AVX, pointer-width, DLL, model, firewall, or reference admission.

The existing sanitized-environment regression was strengthened to assert both forwarded values while retaining its exclusions of unrelated/private values and ambient diarization overrides. It failed on the original code (one failure: missing architecture), then the same whole 28-case module passed on the correction in 0.582 seconds. These are local synthetic results. Corrected Windows DLL/model execution remains pending a separately reviewed exact-source activation.

The original earlier run 47596704853 remains preserved separately under failed-preflight-47596704853. No failed attempt is relabelled. Native geometry, thresholds, scoring, references, original CLI controls, C ABI lifetime logic and workflow are unchanged. Quality gate remains NOT_DEFINED and acceptance NOT_CERTIFIED.

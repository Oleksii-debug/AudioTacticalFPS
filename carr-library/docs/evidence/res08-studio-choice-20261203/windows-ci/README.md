# Actual Windows Studio command qualification — 3 December 2026

Run 47060264560 / job 144093711011 completed successfully on Windows 2022 with
CPython 3.11.9. The exact verification control is 231eea844da56e7be38753b9ac85619b6ecad019.

The actual test-only baseline 36e79f4dcb85f42d1cb47403865206146844b31b reproduced
both intended command-identity failures: playback followed the later highlighted
B.wav instead of the explicitly requested A.wav; segment navigation reached
5600 frames instead of the requested 1600 frames. The strict receiver admitted
exactly 2 failures, 0 passes and 0 skips as REPRODUCED.

The complete fixed gate on 151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1 passed all
9 modules and 252 cases, with 0 failures and 0 skips, including all 26 original
selected-command cases. Both checkouts retained their exact original Git
commit/tree/source identity and clean executable inventory before/after.
The application distribution was absent throughout the observed source gate.

The original decoded job log is retained exactly as returned by the
GitHub connector, including its original timestamps, diagnostics and CRLF.
The adjacent JSON preserves both full machine verdicts extracted from that log
and the completed job/API artifact metadata.

Artifact 15706486034 is 15967 bytes; the upload log and API report SHA-256
9780a6b3f5bf94d3d74bc2dda5632f2a5c16c20fb5f847c33cbfc5d49ac1daa8.
The ZIP has not been independently downloaded or inspected.

This is actual Windows source qualification using a real PCM worker and
synthetic output. Hardware playback, installed-product acceptance, NVDA and
listening are separate and are not claimed here. The Linux job was still queued
when this Windows evidence was preserved.

# Original Windows common-suite timeout: reconstructed bytes

Original run [47160063345](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47160063345), job 144444747479, control `4fe643454d0a5564e67a9fe69db8e2a93f063abd`, product `c034269e998ea9632d5b2a9899f12aab557b3a2a`, remains FAILURE. Its 251-suite common step was killed by the 32-minute outer step budget. This collection does not create a test PASS.

The read-only collector run [47172975142](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47172975142), job 144491103918, control 4a60ef42, completed successfully. It authenticated the exact 247421-byte original artifact SHA256 23cba1234f98caaab00e0acdd86481c0c3c0e7b1a8426e0012f961c6c7f6bd57 before reading every member and its CRC. The authoritative exact digest is also in collection.json (the machine-readable record is retained unchanged).

## Observed partial run

The recovered common.log is 739432 bytes, SHA256 aed8204a9a3edb02d996ade06b5129680052c268f449b73aa80532d210917e61. All 128 original base64 chunks were decoded and individually rehashed, then all three complete selected members were rehashed. The 229-member inventory is retained. common.json and common-failure.txt are absent; nothing is manufactured in their place.

There are 116 RUN records. 114 suites have terminal outcomes: 112 normal PASS, one test_ci_check failure containing the two already-known receipt-fixture cases, and one inner 600-second whole-module timeout in tests/research/test_academic_library.py. Two suites were in progress at the outer cut: tests/audio/test_model_manifest.py and scripts/qualification/res07/test_product_diarization_probe.py. 135 of 251 suites had not started.

The academic module's last printed node is test_duplicate_preview_budget_rejects_fanout_without_writes[ris], after 90% progress. The immediately preceding 2000-reference/2000-input budget test printed PASSED. No 120-second faulthandler stack appears. The whole-module timeout does not establish that the final small RIS case itself hung.

The 113 normal completed suite durations sum 3244.45 worker-seconds. Adding the actual 600-second academic timeout yields at least 3844.45 worker-seconds, already about 32 minutes at two workers, before the remaining 135 modules. The largest completed modules are exact_edition (31 PASS, 575.52 seconds), managed_academic_migration (41 PASS, 525.12 seconds), and incremental_backup (39 PASS, 199.47 seconds). These are observed durations, not extrapolated performance guarantees.

## Next gate decision

The 32-minute outer budget demonstrably cannot cover this workload. A future complete gate needs an explicit finite partition/budget based on measured modules while preserving all 251 modules, the strict per-module verdict and actual ownership. The academic 600-second outcome is a separate actual failure to resolve or re-observe on the already-running corrected source. It is not repaired merely by changing the outer budget. No running gate was cancelled or changed, no test was filtered, and no new execution was performed by the collector.

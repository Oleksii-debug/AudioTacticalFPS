# G integrated Windows: original installed UTF-8 fixture failure

1. Actual head `70fb26ae2cac8bca0a3583f19dc70c360cf1db37`, run `47538139024`, attempt 1, job `145730101545` failed at step 47 on 2026-12-05 at 17:53:04 UTC. This is an actual test failure, not a workflow timeout.

2. The complete original job log and artifact are retained byte-for-byte in the archive. Artifact 15945721336 has 464 members; every CRC and SHA-256 was verified. The artifact name contains the pull-request merge SHA, while its tested-commit and application-source receipts explicitly bind the built bundle to the G head above, 561 payload files, and 489 runtime Python files.

3. Worker A reported `tests/test_transcription_diarization.py::test_full_attention_native_child_retains_mode_through_save_reopen_export` failing at line 719. Its direct `Path.read_text()` used cp1252 on an exported UTF-8 JSON with Ukrainian text. The original installed interpreter receipt records `utf8_mode=0` and `default_encoding=cp1252`. The resulting UnicodeDecodeError is preserved.

4. Worker A retained 1,676 completed passing records and one failed record; worker B retained 101 completed passing records before both owned families were stopped and verified quiescent. No merged JUnit was created. For the affected whole 94-case module, the installed run retained 89 passes and one failure; four cases were not reached.

5. The same 94 IDs passed in the earlier source phase in 28.08 seconds with zero skips. That source route has PYTHONUTF8=1 and does not establish the failing installed cp1252 condition. The slowest reported individual source call was 1.13 seconds. No observed platform skip or long native case requires changing the module's limits.

6. The authorized repair is exactly one test-fixture line: add `encoding='utf-8'` to that exported JSON read. The original and prepared bytes, exact diff, and inverse receipt are included. Removing this single keyword restores the entire original module AST and exact bytes. All payloads, assertions, parameters, and 94 case IDs are retained. No runtime, packaging, lock, selector, or deadline change is included.

7. The module is already selected by the canonical owner's installed bulk A and protected focused inventory. The repair belongs in the next source candidate, with the corresponding finite test-file pin refresh. Actual Windows qualification with UTF-8 mode disabled and cp1252 admitted remains required; no acceptance is transferred from the failed G run or the earlier source PASS.

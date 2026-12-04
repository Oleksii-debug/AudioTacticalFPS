# Corrected diarization fixture: actual Windows qualification

Run 47335110350 / job 145048365761 completed SUCCESS against the exact five-line fixture correction f0f23b2e22f3252fe98435eb8876d9f072b43f48. All original 79 assertions passed, with zero failures, errors, skips or expected-failure outcomes. The stock CPython 3.11.18 parent retained utf8_mode=0 and Windows cp1252.

The correction adds -B only to the two synthetic Python native peers and explicit UTF-8 decoding only to the three product-authored export reads. The product implementation and all original assertions remain unchanged. The real JobProcess class, constructor arguments and cleanup implementation were preserved. All 30 actual successfully created JobProcess families had original settlement observed before any diagnostic fallback; the method observer was restored exactly.

The complete 4,019-file runtime inventory was byte-identical before and after execution, with no additions, removals or changed bytecode. Its original copyreg cache was preserved, not repaired. The observed result.json is retained as OBSERVED; summary.json reports PASS only after the independent strict case, family, source, input and runtime checks.

All 16 original inline records and the complete job log are retained byte-for-byte with metadata and hashes. The uploaded artifact was not downloaded. The original 78-pass/one-failure observation remains FAIL in d37e7bdd0fe00fd3200edff28db5488e59167024. This qualification does not identify every historical writer, relabel the failed full producer, or establish complete-bundle/model/installer acceptance.

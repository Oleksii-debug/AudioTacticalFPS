# Original diarization fixture: actual Windows observation

This records the unchanged 79-case module under the original CPython 3.11.18 runtime and non-UTF8-mode isolated parent. Run 47332814684 / job 145040516707 ended FAIL. Its original pytest result was 78 passed, one failed, no errors or skips.

The failure is the ninth case at line 230: the test reads the product's UTF-8 subtitle-project.json using the Windows cp1252 locale, causing UnicodeDecodeError. All original assertions and source bytes were unchanged.

The complete runtime inventories show 33 existing bytecode caches changed and two caches added during the original whole-module execution. The original 4,019-file inventory was unchanged by venv preparation. No non-cache runtime file changed. These observations do not identify a historical writer in the failed full producer.

A separate observer defect left its launch list empty: the original run_process directly constructs JobProcess, bypassing the patched start_owned_process alias. Its incomplete-settlement receipt is retained verbatim; it is not evidence of an actual cleanup failure. The final result.json was therefore not emitted. No diagnostic or product qualification is claimed.

All 15 original inline records, the complete job log, API metadata, exact runtime differences and first traceback are retained with their byte lengths and SHA-256 values in index.json. The uploaded artifact was not downloaded; the original inline bytes were independently reconstructed and verified. No inference, model acquisition, installer delivery or product modification occurred in this observation.

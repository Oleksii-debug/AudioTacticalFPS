# Original Windows Qwen source-fixture failure

The exact original decoded log for run 47045105402 / job 144042811815 on aa0bd37b620d221e12865e6e549de98dba2e94d1 is preserved. It reports 59 passed tests, eight passed subtests and two pytest setup/teardown errors: automatic parameter IDs placed the oversized health-response bytes into PYTEST_CURRENT_TEST, exceeding Windows' 32767-character environment value limit. No native model result was reached.

Product fixture-only child 6fffac9488b806f1e889b31e018329f4ae497736 adopts three explicit short IDs from live blob 9545eb4e94160ad83ca00bcc597aed4f50c7b277. It preserves the exact oversized inputs and all refusals; the full application source remains the original 151c05 source tree. Corrected control 91fdf6be63ac7df4c4138b2c395a5efd3ba18e32 started run 47069394077. That corrected run remains unaccepted until actual execution. Original full64 attempt 47065778926 remains attributed to control 37f403 and product 151c05.

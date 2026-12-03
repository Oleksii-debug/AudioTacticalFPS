# Actual process-loopback portable source result

Control `9d5b6fd253670e36eee3bdbd2f0f4dac4eb86295` ran in Actions run `47216784686` against exact prototype `d23ed76dbab260f94828386edebd861ec39928d3` / tree `a10dcbf82fa7ef99e06bca6540903604e6febaeb`.

| Job | Runtime | Complete methods | Failures / errors / skips |
| --- | --- | ---: | --- |
| Windows `144648281156` | x64 CPython 3.11.9, isolated fresh stdlib venv | 95 | 0 / 0 / 0 |
| Linux `144648281656` | x64 CPython 3.11.18, isolated fresh stdlib venv | 95 | 0 / 0 / 0 |

The 95 methods comprise all 17 new process-loopback methods plus the unchanged complete endpoint 27, WASAPI 27, and paired-owner 24 modules. Both jobs compiled all nine complete source/test files before collection. Expected failures and unexpected successes are also zero. Source/control commit, full tree, application source tree, bootstrap tree and clean tracked/untracked/ignored inventories agree before and after.

Both full fetched primary logs are retained unchanged. Each literal `PROCESS_LOOPBACK_SOURCE_QUALIFICATION` JSON payload is retained separately. The original unittest log was reconstructed by removing only the Actions timestamp prefixes from its emitted lines; its exact 19,652 UTF-8 bytes and SHA-256 match the actual controller's original-log receipt independently on each OS. These are original test outputs, not recreated test results. The artifact metadata/digests were retrieved; the ZIP archives were not downloaded for this reconstruction.

Both records' driver and manifest SHA-256 values match the frozen control files, and the compiled test Git blobs and complete method inventories match the committed manifest. `reconstruction-checks.json` records the original primary and unittest hashes.

**Scope:** portable source contracts PASS. Native COM/audio activation, a real NVDA process, keyboard-to-speech execution, actual process-loopback samples, application build/install, and physical or semantic listening remain NOT_RUN. The existing endpoint-loopback zero-signal and eCapture-denial evidence is unchanged.

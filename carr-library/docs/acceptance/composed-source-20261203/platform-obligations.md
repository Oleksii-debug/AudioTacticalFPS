# Complete platform obligations in the composed source gate

The current mapping selects 252 complete modules: 245 strict offline modules, three complete mixed modules and four isolated numeric-loopback fixture modules. Linux schedules 228 modules including loopback; Windows schedules 250. All 244 earlier module paths remain. This candidate is unexecuted and awaits final source composition and review before publication.

## Exact execution boundary

The whole mixed modules are `tests/storage/test_res12_restore_writer_close.py`, `tests/test_res12_persistent_admission_gate.py` and `tests/audio/test_res12_read_descriptor_adoption.py`. Each executes in a separate interpreter using the product's strict `ci_check.PYTEST_CHILD` and `_run_test_process`. The existing offline policy, 600-second per-suite bound, native-family settlement and XFAIL/XPASS/deselection refusal remain. No node selection, platform mocking or skipped-guard edits are introduced. The sole product-runner change is the explicit Qwen3 loopback fixture allowlist entry.

The receiver retains original JUnit and stdout/stderr, child exits and source hashes. Every collected classname/name pair must match one of the 30 explicitly reviewed node IDs, including all 16 earlier nodes. Missing, extra, duplicate, changed, failed or errored nodes and unexpected skips refuse acceptance. All complete modules run even after an earlier mixed module fails. Linux must observe 26 passing mixed cases and 4 exact native-platform skips; Windows must observe 18 passing cases and 12 exact skips. Strict groups still require zero skips. Final totals include these real mixed skips and must never be relabeled overall zero-skip.

## Finite source and dependencies

The same eight receiver-only contracts exercise independent full fixtures for all three mixed modules and reject misleading evidence. NumPy 2.3.5, SciPy and pyannote.core retain their existing hash-locked closure. all 22 media modules retain the pinned Windows FFmpeg runtime before/after checks; Linux explicitly does not schedule them. Six new common modules cover dialogue admission, DirectShow inventory authority, completion-receipt LRA, Qwen3 wire policy and both complete profile/translation locale interfaces. The new descriptor module retains six cross-platform Windows-dispatch cases, five real POSIX-only cases and three actual Windows-only cases.

`scripts/qualification/res07/test_der_capacity_oracle.py` was already a complete common module and remains selected with its real numerical dependencies; its latest added cases are included. A full comparison from c737 through the new union found nine changed product test modules; all nine are explicitly included, including the complete receipt and two UI suites absent from the prior manifest.

## Exact product and status

Product `ab63415b2c9f9f0500ee587a9a22502c44a39ba3`, root tree `9481a7ad04b71aa0d7b7b8044c68c5eb046efd60`, source tree `f997593d37636f2b621d76745b0939150aa4d188` and strict runner `a5d05b22f5d72c51665cc27ce878d554fb0cd63b` are literal source bindings. all 252 selected module files were found in that immutable tree. Two workers, 32-minute common step, 12-minute media step and 45-minute job remain unchanged.

Original e469 results remain scoped to c737: Linux 220 modules/7,728 passed/one exact mixed skip; Windows 242 modules/10,096 passed/seven exact mixed skips. They do not transfer to this candidate. Source/parser execution for this new mapping remains NOT_RUN. No model inference, native NVDA, application build/install or managed update claim follows.

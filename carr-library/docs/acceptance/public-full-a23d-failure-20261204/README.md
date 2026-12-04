# Full T: original failure and completed scopes retained

Full public run `47365789504`, attempt 1, used exact source `a23d033720d1917d99fd27113c48e69ce02df9c2` and finished **FAILURE**. Integrated Windows job `145155079924` failed at step 47; keyboard job `145155080661` and Linux job `145155080743` finished successfully. This packet does not accept the complete installed product or the 6,610-case aggregate.

## Exact failure

Step 47 ran from 16:33:22 to 16:57:58 UTC, 24 minutes 36 seconds, inside its unchanged 60-minute cap. The owned controller stopped after worker A retained a selected-test failure. Read-only diagnostic E subsequently recovered the original `A/failure.json`: `test_parent_compare_conflicts_preserve_current_generation` failed at `tests/sync/test_vault.py:154`, where `list_snapshots()` returned `(second, first)` instead of `(first, second)`. Both original receipt timestamps equal `2026-12-04T16:57:53.172527Z`; the preceding parent/head/refusal checks passed.

The complete original selected record is retained under `../installed-bulk-original-reader-e-20261204/A-failure.json`, Git blob `1dde0c9ae6a9ee5b0e75b0f12a75c95c9d9f6ab6`. E's complete 14-entry manifest is `09e5e7bc2e6467dc62ce9b084ae8f7549cc27420`. This is an actual assertion failure, not the earlier pytest-subtest observer error and not an outer timeout. Any subsequent source correction and qualification require their own evidence.

## Completed actual scopes

- Source strict suites: **444 invocations, 12,125 passed**, zero failed or skipped; every strict summary reconciles to its actual rows.
- Assistant source scope: **129 modules, 5,711 passed**, with **55 explicit Windows policy deselections**.
- Installed numeric-loopback contracts: **3 suites, 133 passed**. Five unmasked embedded fixtures passed under CPython 3.11.18, preferred encoding `cp1252`, UTF-8 mode 0.
- Installed encrypted-transfer scope: **383 passed**, with **15 explicit platform deselections**. The full `test_vault.py` module had completed in this earlier process; the later bulk process recorded the failure above.
- **40 installed native report objects** recorded PASS. Their full original values, including stated NOT_RUN limits, are retained separately.
- Worker B completed **98 cases**, 474 installed Python-file checks and native DLL checks. Original process records show B exit 0, A exit 1, both families quiescent. Partial A progress is excluded from accepted case totals.
- Keyboard: **10 suites, 302 passed and 14 native PASS reports**. Linux: **233 strict suites/6,341 passed plus 5 assistant suites/751 passed**. Its 87 nested subtests are kept separate from case counts.

These are execution scopes, not a claim of unique tests across repeated source/installed invocations. The first five full bundle seals passed. The sixth post-bulk seal, merged 6,610-case JUnit, final required-name/271 validator and final source-wheel recheck were not reached. Step 48, the standard installer lifecycle, was skipped.

## Original bytes

`integrated-original.log`, `keyboard-original.log`, `linux-original.log`, the terminal API JSON and `sibling-independent-review.json` retain the original records. `count-ledger.json` preserves all strict and assistant rows; `installed-native-reports.json` preserves the 40 actual report objects. `observation.json` binds outcomes and their limits to these identities.

The integrated artifact is `15862699206`, 1,303,478 bytes, SHA-256 `a85bb0f637a4190764ab99bd3a128c2bef311182eba9bd2ee0ea3179c7d67546`. E recovered all original bytes and verified every one of 432 members; the complete lossless archive is retained in the adjacent E packet. A's JUnit and execution report are actually absent after owned fail-fast cleanup. No full-success result is inferred from that absence.

No tests, model inference, source edits, or ref changes were performed to create this evidence packet. The failed result remains retained and blocks publisher Q2 activation.

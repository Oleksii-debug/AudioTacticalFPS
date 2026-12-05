# DONE: installed spawn identity and composed strict test controller

This record accepts the named controller scopes below. It does not qualify a complete Windows archive, all application tests, models, hardware, or the final product.

## Canonical reproduction and repair

The baseline is canonical `77cdaa0fdc2ddb73f96f42a0d2a77c32454a1778`, tree `4918d85c259a0a429787c0b1186d1e38809b2722`. Its controller was Git blob `d7f3c2c2f7bd08b7d16d8c4196e532b95ab0e6fb`.

The exact three-case real-spawn regression from donor `250212382a174f7e40a4f658c4f16d0ee71ff59f` produced **1 PASS / 2 FAIL** before the repair. The installed cases showed real children loading source `bootstrap`, while the source case passed. Both normal children and children exiting through `os._exit(73)` were exercised, including an unrelated installed package named `tests`. Original [log](canonical77/baseline-three.log) and [JUnit](canonical77/baseline-three.xml) are retained.

The unchanged canonical SQLite commit-death module then reported **15 PASS** under ordinary `--installed`, yet a passive SQLite audit observer proved that all **9 actual multiprocessing children** loaded source `bootstrap`. The pytest parent used the installed package. This is a demonstrated false installed attribution, not an assertion that the fifteen application behaviors failed. See [original controller log](canonical77/baseline-death15.log), [all ten process observations](canonical77/baseline-death15-origins.json), and the [observer source](canonical77/origin_observer.py). The observer imports no application modules, changes no search path, and does not prebind production packages.

Only the donor's [three controller hunks](canonical77/exact-donor-controller.patch) were applied. The private per-suite spawn main binds the two verified installed production roots, verifies their file/package origins, and restores the original test import ordering before multiprocessing unpickles its target. Canonical overlap checks, loopback policy, deadlines, and process-family ownership were retained. No application code or death-test assertion was changed.

Afterward, complete controller modules gave **64 + 3 = 67 PASS**, with **82 separately reported subtests**, no failure or skip. Ordinary installed SQLite commit-death again gave **15 PASS**; its parent and all nine actual children now used the private installed production roots. File-backed modules were checked by digest; namespace package paths were checked against their exact private installed directories. See [controller log](canonical77/fixed-controller67.log), [installed log](canonical77/fixed-death15.log), [origin observations](canonical77/fixed-death15-origins.json), and [summary](canonical77/qualification-summary.json).

These installed results belong to the fresh canonical77 wheel: **478 declared Python files / 550 payload files**, SHA256 `fb32b1dc304d84699c7d4827f65c58d210efea7b383dd03c15e6f9f023bf2fac`. The existing source-wheel verifier compared every admitted payload byte to the exact committed source before installation. [Identity](canonical77/current-wheel-identity.json) and [build log](canonical77/current-wheel-build.log) are retained. A preliminary build made before an asynchronous checkout settled was correctly rejected for three absent SAPI files; it was never installed or used as accepted evidence. Its [rejection record](canonical77/rejected-pre-switch-wheel.json) is preserved.

The independent pre-publication check found that canonical receiving commit `b6b1ecfc4654e1d9689a0ad16c58fb509aead7df` already contained the exact fixed controller `269ec41b58a8688b9ab743924ff755583be7e562`, spawn regression `b75ec9a731cf71532be96d6a1aac5113bc2b05c7`, both source selectors, and its matching active controller pin. No duplicate source PR or branch overwrite was performed. The later receiver's larger application inventory is not claimed by the canonical77 wheel evidence above.

## Full product composition controller

The same exact spawn hunks were applied to the full composition, preserving its stronger completion-phase counters and strict JUnit structure/identity checks, together with the canonical selector overlap guard. Reversing only those hunks reproduces the complete original full controller byte-for-byte; [patch](full-composition/exact-spawn-receive.patch) and [qualification](full-composition/qualification.json) record this check.

The existing canonical test module required four narrow reconciliation hunks. Two successful synthetic XML fixtures gained the required `tests`, `errors`, `failures`, and `skipped` attributes. Two empty/missing-function expectations now require the precise earlier strict-JUnit rejection, failed-suite summary, and absence of a PASS; the missing-function case still forbids whole-module fallback. All **64 test methods** remain. The [exact patch](full-composition/strict-controller-test-reconciliation.patch) was independently reviewed and accepted by the project-discovery worker.

The first full run had four failed outer cases, including nine failed subtest reports; the fixture-only retry left two obsolete diagnostic expectations. Both original logs remain: [initial](full-composition/controller67-baseline.log), [fixture-only retry](full-composition/controller67-fixture-only.log). These are not hidden or substituted with later successful output.

Final full-composition qualification on **CPython 3.11.18 / pytest 9.0.2** executed five complete modules:

| Module | Passed cases |
| --- | ---: |
| `tests/packaging/test_ci_check.py` | 64 |
| `tests/packaging/test_ci_check_spawn_origins.py` | 3 |
| `tests/packaging/test_res15_nested_outcome_receipts.py` | 16 |
| `tests/packaging/test_res15_runner_receipt_structure.py` | 25 |
| `tests/packaging/test_res15_strict_lifecycle.py` | 11 |
| **Total distinct cases** | **119** |

All have **0 FAIL / 0 SKIP**; the 82 subtest reports are separate from the 119 cases. Exact [64+3 log](full-composition/controller67-fixed.log) and [52 stronger-policy log](full-composition/stronger-receipts.log) are retained.

Qualified controller blob: `10c7e0591d7abb2ff480feb75d45c93319dcd870`. Qualified existing test blob: `62baae35d2fef49b709d844549999e82e5493c33`. Spawn regression blob: `b75ec9a731cf71532be96d6a1aac5113bc2b05c7`. The final receiver must bind its active controller pin and finite selector-plan test pin to these exact inputs. Full-composition installed application acceptance remains a separate execution; these source-controller results do not substitute for it.

[manifest.json](manifest.json) records sizes and SHA256 digests for all 44 retained primary evidence files. Raw logs and process observations were copied byte-for-byte.

## DONE: final active pins and bulk-controller compatibility

The final read-only [pin review](full-composition/final-pin-review.json) verified all six active bulk-controller workflow source pins, all 109 finite-plan module pins, and the reader SHA256. The plan retains every non-pin field and selector order from canonical `3881044b629d2367dc186933890f97a2330ae539`; its source/installed/media selections remain 105/81/19, with 12 Windows counterparts. The 24 module-pin replacements for the composed source, including the corrected controller test, are explicitly listed in the review and each matches its actual file. This identity audit does not itself execute those 109 modules. The complete main CARR Windows workflow is byte-identical to that canonical receiver.

The final bulk helper is `5dc5e3c74e89648994ecae5e05a70864cb581308`. Its executable AST is identical to canonical388 except the three source-count constants: 489 Python files, A6761/B118, total6879. Thus its existing selector order, intentional repetitions, budgets, process control, and receipt rules are preserved. The 6879-case application cohort is not claimed as executed by this check.

The unchanged complete bulk-controller regression module then executed **27 PASS / 0 FAIL / 0 SKIP**, once, with input hashes unchanged before/after. Its **41 subtest reports** are counted separately. [Command and hashes](full-composition/final-bulk27-command.json), [actual log](full-composition/final-bulk27.log), and exit status are retained. This is additional controller compatibility evidence, separate from the 119-case controller/receipt scope and from application qualification.

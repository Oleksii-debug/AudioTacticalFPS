# SAPI, packaging and UI acceptance — DONE, scoped

The fresh isolated installed package at source commit `7d1f0ae41d3a69d138346471efc682484d7c3833` passed **21 complete modules / 784 parent test cases**, with zero failures or skips and controller exit 0. The exact previous 15-module SAPI selection contributes 514 cases; the six portable packaging/UI modules contribute 270. These are one combined installed run, not duplicated unique coverage.

Each of the 21 workers independently verified all **489 declared installed Python files** against the checkout. The interpreter was the physical Python 3.11.18 executable `python-qualification` in the fresh installed environment. The invocation uses `-I -B -X utf8`, `--installed --jobs 2`, no `PYTHONPATH` injection and the ordinary offline policy. All 828 recorded runtime, packaging, bootstrap, script and selected-test inputs stayed unchanged during the run.

`strict-installed-21.log` preserves the original 150534 log bytes. Its SHA256 is `471d1ba6aa56cf2517276c5e9d4dbbde6ee6cc4bb524b0a1c13050f26f9c2ed0`. `installed-invocation.json`, `installed-result.json`, `installed-selectors.json` and `acceptance.json` provide exact commands, identities, per-module counts and checksums.

## Preserved source qualification and original adverse result

The earlier six-module source run passed 270 cases with zero failures or skips, and all 518 recorded inputs stayed unchanged. This source run preceded receipt of the latest canonical import changes; it is retained with its original input hashes rather than relabelled as an execution of the final source commit. The new installed run above qualifies all six modules on the final installed package.

The original seven-module run is retained without edits. It exposed one wording conflict in the newly explicit owner-local two-archive route. Production now uses the explicit selected entrypoint wording for that route while retaining existing default-route instructions; the complete delivery-archive module then passed 107 cases in source and installed modes. No test assertion was weakened.

The seventh module, `test_local_install_setup.py`, produced 41 passes and one explicitly Windows-only skipped test on Linux. Its strict controller therefore failed. It is excluded from the six-module portable scope; this record does not turn that skip into a pass. The Windows owner workflow continues to require the complete module.

## Owner workflow and current-code preservation

The independently accepted final owner workflow blob is `3bf534dedacfe97f09dcb578b92d6fb6d48948a9`. It retains both exact 42-module recovery selections, real native Save All EN/UK epoch receipt checks, owned NVDA process checks, setup stages and all timeout budgets. All 49 modules from the current canonical import/OpenVoice receipt are required in both modes. The 18 previously absent audio suites were added to existing source-SAPI and installed invocations. All 13 PowerShell scripts parsed successfully with the actual PowerShell 7.7 parser; this is syntax acceptance only.

The separate structural review retained every one of the current canonical's 534 runtime files. Of 159 functions changed by canonical since the common content base, 156 remain AST-identical and three reviewed extensions preserve current constraints. Of the 288 older modified functions, 287 exactly match the donor and the sole combined method changes only its localized queue label. Four replaced private callbacks have their source/cancellation/review/session guards preserved or strengthened. Full inventories and rationale are retained here.

## Execution boundaries

This packet records actual portable source and isolated installed execution. It does not claim a successful new Windows owner bundle, native Windows controls, licensed real SAPI4 voice, physical keyboard or Save All NVDA execution. Those outcomes require their own actual Windows receipts.

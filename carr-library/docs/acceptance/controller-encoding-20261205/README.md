# Exact Windows controller UTF-8 acceptance — 5 December 2026

**PASS within the controller scope.** [Run 47513323427](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47513323427), job `145653278826`, completed on exact commit `ee583c784ddade50155d9a2bcd59b617b3518c85`, tree `eb9643a5a315a74b7352d38878bfdd346c145d4e`.

This directory retains the [original Actions artifact ZIP](controller-source-encoding-ee583c.zip) byte for byte and a [machine-readable receipt](receipt.json). The archive was neither unpacked and recompressed nor edited. Its size, SHA-256 and member CRCs were independently verified after download. The documentation parent is `0526d99e27902fd4a175b726a6a77d84d27f7d3d`; the tested source is the separate exact `ee583c` commit above.

## Executed result

| Execution | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Complete source controller module | 10 | 0 | 0 |
| Complete isolated installed controller module | 10 | 0 | 0 |

Both original logs explicitly record `test_desktop_installs_help_hook` as passed. These are two executions of the same ten test IDs, retained in the receipt. The source gate ran before application installation; the installed gate used a fresh wheel and the unchanged strict `ci_check.py` child behavior.

## Runtime and unchanged bytes

The archived runtime and package receipts record Python **3.11.9** on Windows, `isolated=1`, **`utf8_mode=0`**, and **`encoding=cp1252`**. The correction passed without forcing the isolated process into UTF-8 mode.

- **2544 tracked source files** remained unchanged; the original before/after source receipts are byte-identical.
- **561 installed application files** remained unchanged; the original before/after package receipts are byte-identical.
- All **489 declared Python files** matched the exact source checkout. Both `carr_library` and `bootstrap` originated from the interpreter's actual `site-packages` directories, recorded in full in the original receipts.

| Preserved object | Bytes | SHA-256 |
|---|---:|---|
| Original artifact ZIP, ID `15929641652` | 297575 | `d535ce7f832de732d7ecd13073f4a7f918b8dce35bbff10e65864a0639fcb284` |
| Source-before and source-after JSON, each | 297968 | `7ef4d93b364bd8f0bb71a733b5fb20b415ae4a249a3d957086a0ef962efd56f8` |
| Package-before and package-after JSON, each | 64244 | `58d8a2c90460de28eab285c301c069e4e6b82ef4ebe5bae69c25244120f357c7` |
| Built wheel | 2867700 | `c67bc37bdcf1960ec5cf658400fea5635204720247cd59c0132c212defbfaba2` |

The wheel is `universal_research_library-0.2.0.dev3-py3-none-any.whl`. The original archive contains 11 evidence files: runtime and dependencies, both execution logs, both source receipts, both package receipts, the wheel receipt, tested commit, and tested tree. Artifact name: `controller-source-encoding-windows-ee583c784ddade50155d9a2bcd59b617b3518c85`.

## Historical failure and scope

[The broader `300fc` run 47510652421](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47510652421) remains **FAIL**. Its Windows installed controller test used an implicit text encoding and failed in CP1252 decoding at byte `0x9d`, offset `36687`, before its AST assertions. The candidate tested here adds the explicit UTF-8 argument to that fixture read and preserves all assertions and the clock fixture.

The **11 native publication checks that passed on `300fc` remain separate evidence**. This follow-up did not rerun native publication, the full 56-module qualification, manual NVDA, third-party reader interoperability, or whole-product acceptance. Its success applies only to the exact controller scope and source recorded above. The four older original qualification archives remain in the unchanged documentation parent. This publication changes documentation only and does not activate a producer or product source.

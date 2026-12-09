# DONE: reviewed source integration; final Windows acceptance not run

This small packet preserves six original local evidence files for the final source composition. It is separate from the immutable six-packet [earlier acceptance collection](../res-finish-20261204/README.md). No environment directory, installed dependency, product ZIP or reconstructed original log is included.

## Exact source identities

| Scope | Commit | Tree |
| --- | --- | --- |
| Earlier d049 integration and six-module source cohort | `fd1f6e72e457f2ad2f822153d56cf983c678808e` | `8b1baaaced361d0d1f509d581938a8ae3290618c` |
| Final source-only integration | `cd193124665801eef5fea30a6e60c1513ef9d182` | `d438c8cbd1f53446d8b939145fdc2da93296f165` |
| Source plus previously retained documentation | `b8a600b64d9d5ce585f4855535205592aaa23112` | `25ff3c2c746898224c5af5f5208f49066e4b450b` |

The final controller tests ran against staged tree `d438c8cbd1f53446d8b939145fdc2da93296f165` before its merge commit. The original [provenance](00e8-integration/provenance.json) therefore records pre-merge HEAD `fd1f6e72` and merge head `00e8a727`, with that exact final staged tree. The later `b8a600b6` merge changes only 142 documentation paths. These source/tree relationships were read back locally when this packet was prepared on 4 December 2026 at 23:40 Europe/Budapest (22:40 UTC).

## Executed source tests

All retained source logs use Linux CPython 3.11.18 and pytest 9.0.2. Their cohorts remain separate.

| Source and original log | Result |
| --- | --- |
| Final d438 [controller-source.log](00e8-integration/controller-source.log) | `test_ci_check.py`: **64 PASS**; `test_installed_bulk_qualification.py`: **27 PASS**; both complete required suites, zero failures/skips. The bulk controller report separately contains 40 passing subtests. |
| Earlier 8b1 [essential-source.log](d049-integration/essential-source.log) | Five complete modules passed: bulk controller 27, Matroska extent 54, AVI extent 9, publication text identity 12, reader capture original 27. OmniVoice had **1 PASS / 88 SKIP**, so the required runner correctly marked the overall six-suite attempt **FAIL**. |
| Earlier 8b1 [omnivoice-pinned-source.log](d049-integration/omnivoice-pinned-source.log) | **83 PASS / 6 FAIL / 0 SKIP**, retained unchanged. NumPy was installed in the virtual environment, but the test's resolved interpreter escaped that environment. |
| Earlier 8b1 [omnivoice-copied-source.log](d049-integration/omnivoice-copied-source.log) | **89 PASS / 0 FAIL / 0 SKIP** after correcting the local interpreter environment. The test and product source were not edited to obtain this result. |

The final results for the earlier six-module cohort are **218 PASS**: the five accepted modules from the first log (129) plus the complete OmniVoice retry (89). This is a result assembled from explicitly identified completed module runs, not a claim that the original six-suite invocation passed. The two failed environment attempts remain primary evidence. The final d438 controller run is a separate later cohort; its bulk controller cases overlap the earlier cohort and are not added into a unique grand total.

The environment diagnosis was independently checked while retaining this packet. The original `testenv` and the resolved base interpreter have no NumPy. Both prepared virtual environments have **NumPy 2.3.5**. The first interpreter is a symlink; `Path(sys.executable).resolve()` in the unchanged test selects the base interpreter without NumPy. The copied interpreter is a regular file whose resolved path stays in its environment, where NumPy is available. These read-only interpreter/import observations are recorded in the [derived receipt](review-receipt.json); they are not new test execution. No environment folders are retained.

## Independent review and admission

Reviewer `/root/runtime_audit` accepted exact tree `d438c8cbd1f53446d8b939145fdc2da93296f165`. The review statement was delivered to `/root` and forwarded for this receipt. It confirmed:

- Five actual recording-only `ci_check.main` owner preflight calls: source selections **1 / 19 / 24**, installed selections **32 / 16**; each exited zero and admitted every selected module exactly once. Installed flags were preserved and loopback remained disabled.
- Finite-plan preflight populations **105 source / 81 installed / 19 installed media**, all admitted exactly once; **109 finite-plan pins** and **six dedicated bulk-workflow pins** matched the reviewed bytes.
- Removing only the 13 newly added `ci_check.main` lines reconstructs the prior controller. All 59 previous test methods and their assertions remain, with five new methods. Reversing only the two SAPI 4 plan pins reconstructs the exact `00e8a727` plan.

These are **review and admission results, not pytest execution or Windows runtime acceptance**. The plan SHA-256 is `eb90342ee3a2aea92d235eb60b18a086cfcac55cc07d61103943599f6a1d2c3e`. The owner workflow SHA-256 is `9a04db671e41af562d9c9b49eb919539103ac180bc9efd92f01efa4c295790e9`; the latter was independently recomputed from final commit `cd193124` while retaining the packet.

## Inventory and pending execution

The original [inventory](00e8-integration/inventory.json) records **550 wheel payload files / 478 Python files**, with no tests or qualification scripts shipped in the payload. Bulk partitions **A 6517 + B 117 = 6634** are declared requirements, **not an executed acceptance total**. The [provenance](00e8-integration/provenance.json) also records 233/6 selector occurrences for these two partitions and no unresolved merge entries or unstaged tracked changes at capture.

**Final Windows acceptance is NOT_RUN in this packet.** The older owner run `47436660251` belongs to source `b6dd110468706c96c3d5087a5c21640161f59ca8`; its retained pending state and any later result cannot qualify this final source. No final owner ZIP, whole-platform FINAL, installed licensed SAPI 4 synthesis, physical listening or manual NVDA claim is made here.

[packet-manifest.json](packet-manifest.json) hashes every other file in this packet. The six copied originals retain their exact bytes; the README and review receipt are derived documentation. The previously accepted owner ZIPs, original backup failure, six earlier packet manifests and their pending snapshots remain unchanged.

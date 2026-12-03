# Original 1d086 Windows full source91 failure

The exact original Windows job `144072933409` in run `47054062287` completed at source `1d086c5204eb47d405c037ca39333d9cc2460060` with overall FAILURE. All 91 requested complete modules returned strict verdicts: 90 passed and one failed. Their disjoint case totals are 2,897 passed, 19 failed and 0 skipped.

The sole failing module was `tests/ui/test_res11_exact_edition_search.py`: 12 passed, 19 failed, 0 skipped, pytest exit 1. The original traceback includes `ModuleNotFoundError: No module named 'wx'` on the Windows-specific literal-label boundary exercised by headless controls. Other failing cases reported `search_selected_edition(...)` returning False. This workflow installed the declared application base and test dependencies, with no desktop wx dependency. The native accessibility-name mismatch in the separate provider job has its own original evidence and diagnosis; these failures are not collapsed into one verdict.

The exact complete decoded job log is preserved, with all 91 original strict suite rows and GitHub artifact metadata. No result has been rewritten, no failed case is counted as a pass, and no new test execution is claimed. The Linux sibling was still queued when this record was collected.

The artifact ZIP has not yet been independently downloaded, hashed or CRC checked during the executor outage. Its listed digest is the value reported by GitHub. This checkpoint changes only evidence files and leaves production, tests and workflows unchanged.

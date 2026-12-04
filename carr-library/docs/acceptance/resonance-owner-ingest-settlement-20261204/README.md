# Owner import settlement receiving scope — 2026-12-04

**DONE — bounded owner source qualification, verified wheel and independent review.** All **272 cases across 17 complete modules** pass with zero failures or skips. The newly built wheel contains **546 payload files and 475 declared Python files**, including the final settlement helper. Fresh installation-target readback verifies all of those bytes. Published-head installed runtime tests and a new native Windows archive remain separate acceptance steps.

## Exact receiving source

Base this receiving change on `resonance/owner-canonical-convergence-20261204` at `d38aaf8d1e9f007eb3d5c98c07d6b221751d8097`. The local source/test/count checkpoint is `9434705c750a0efe03277cad89ba6d72ba63234c`, tree `9ae9e12542763cc8f957dda0ed2675fe089bc508`. The source and regression donor is accepted `0de2873f7fb594bd6821652241f2223f04434142`. The [18-file manifest](final-manifest.json) additionally binds the reviewed two-line workflow extension. Publication commit identity is attached separately after tree creation; these docs are unshipped additions.

Seven production paths change. The four import/application callers use the accepted settlement contract, with one shared helper. Storage changes only `__init__`, `transaction` and `stage_revision`; audio changes only the existing `_close_stage_resource` contract. The constructor correction moves `row_factory` setup into its existing try and preserves the primary exception when closing fails. Schema, migration, admission branching, backup, owner Book/launcher/UI and unrelated runtime code stay intact. The broad alternative runtime lineage is not merged.

## Preserved defects and complete verification

| Exact check | PASS | FAIL | Meaning |
|---|---:|---:|---|
| Unmodified d38 full storage-owner module | 2 | 10 | Six constructor cleanup defects and four transaction-primary defects |
| Initial bounded 17-module projection | 266 | 6 | Transaction errors fixed; the same six constructor defects remained |
| Final complete 17-module projection | **272** | **0** | All constructor and transaction faults fixed; no cases omitted |

The original [12-case baseline](unmodified-d38-storage-control.log), [initial failed 17-module run](source-strict.log) and [final complete primary log](final-17-source-strict.log) are retained. The final log SHA-256 is `5da8a53692898b79e5bb3e1e26efc3c47f9f4193ae2a7b31254c8dc65a6078c5`. The intermediate narrower 13-module/208-case result is historical and does not replace the final full check.

The eight new whole modules retain all **191** acknowledgement, postcheck, publication recovery, terminal receipt, storage-owner, journal-owner, savepoint and SQLite process-death cases. Nine unchanged owner compatibility modules provide another **81** cases. All eight copied files are byte-identical to the accepted donor, with no removed parameters, assertions or skipped cases. Source/test/count hashes remained unchanged through validation and wheel building. [The detailed receipt](final-summary.json), [independent review](independent-review.json) and [compact summary](summary.json) record the exact boundaries and hashes.

## Wheel and count controls

[The source-wheel proof](final-wheel-verification.json) verifies the actual wheel against checkpoint `9434705c` and identifies SHA-256 `230c9e15d68e37d3aa2a001a4bdbad6a06cead720356ba32525adeea808c4638`. The helper SHA-256 is `46ee504fd24302997cfe73601f9bb74c3f74a19c522032e48ef805d8571b1618`. [Fresh installation-target readback](installed-payload-readback.json) verifies all 546 payload/475 Python files after offline, dependency-free installation. This is byte verification, not application runtime qualification. The binary wheel is not stored in Git.

The helper is automatically included under the existing declared `carr_library.ingest` package. Existing source-wheel, installed-package and public Setup.cmd identity checks remain unchanged. Only the two `EXPECTED_PYTHON_FILES` literals in `installed_bulk_qualification.py` and `diagnose_installed_diarization.py` change from **474 to measured 475**. The independent bulk selection stays **6,637 cases**, with A6,520/B117 and its selector inventory unchanged; runtime-file and test-case counts refer to different sets.

## Additive existing-workflow coverage

The owner workflow changes exactly two command lines. The eight full modules are appended after all existing source and installed selectors: source **57→65**, installed **69→77**. Every earlier selector stays in order. Native routing, SAPI, numeric-loopback, Setup.cmd, installed desktop, NVDA, archive/digest gates, budgets and permissions remain intact. [The workflow review](workflow-review.json) records SHA-256 `01f49dd25a1a8a5ace6e87e5c017365ef77572f21a2695dea1f2649a57bcd77a` and the complete additive selection.

The nine local compatibility modules are not new native workflow prerequisites; this avoids requiring the local real-Tesseract roundtrip before Windows assembly. The current d38 producer is untouched. The receiving PR belongs to the active owner branch, so it does not carry owner-specific workflow changes into `carr-library`. A later coordinated merge starts the existing exact-commit successor producer. Installed execution of the 191 focused cases on the published head and final native Windows delivery are **NOT_RUN in this receipt**.

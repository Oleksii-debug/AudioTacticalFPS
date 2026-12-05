# Exact fe040 source/installed CI review

Overall result: FAIL, run 47508194909, attempt 1, workflow 439379820.
Source fe040a1e3c7f190844c81a6f678caf2b13ec08be; root tree
ba0e04af666f416d24d082c4356324f0ec9ef86c.

Ubuntu job 145637191138: 56 identical whole modules and 1,948 distinct successful
cases in each source and installed scope; exact node/outcome parity and zero
adverse cases. Every installed child checked 489 shipped Python files against
source. The original source/installed text blocks exactly match the timestamp-
stripped primary job log.

Windows job 145637190881: FAIL. All 56 source modules produced terminal receipts:
54 PASS and 2 FAIL; 1,936 passed cases, 0 failed cases, 12 skipped cases. Exactly
6 audio snapshot and 6 library-backup POSIX cases have explicit source
skipif(os.name == 'nt') markers. The strict gate rejects these skipped phases.
The same 1,948 source IDs exist on both platforms; their outcomes differ only
for those 12 skips. Windows wheel build/install, isolated installed regressions
and native installed origin/publication controls were SKIPPED and remain NOT_RUN.

Original downloaded ZIP bytes were checked against API sizes/digests and CRC;
source/tree receipts match the run and committed source. Original artifacts have
8 Ubuntu and 6 Windows text/JSON members, including source contracts. They retain
no wheel payload. The Linux wheel identity is its CI build/install receipt, not
an independently rehashed retained owner wheel.

final-admission.json is the final review; *-complete-admission.json records each
platform's parsed evidence. Node JSON files preserve exact IDs/outcomes. The
bounded audit_original_artifact.py reads retained original bytes only and does
not execute product/tests, rebuild, or change any workflow/ref. Source fixture
and strict-gate snapshots are retained with immutable Git/SHA256 bindings.

Actionable review was posted once at PR 2227 comment 7436525045 after checking for
an existing recipe fix. The existing recipe owner should preserve all Linux
execution and exact finite Windows source/installed parity, keep actual SKIP as
SKIP and reject unexpected skipped/xfail/xpass cases. No global allow-skips.

This donor lacks later 361bc91/54a032be corrections, current case unions and RES07.
No whole-product/owner/NVDA/physical-audio/reader-interoperability PASS is inferred.

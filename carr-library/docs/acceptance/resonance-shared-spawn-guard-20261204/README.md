# DONE — shared installed-spawn CI origin guard

The cloud branch port is based on `33685d453021ee06777c05a561ffc1ee5d3eab44` plus the three exact file bytes recorded in `acceptance.json`. It copies the independently approved private spawn guard and regression module without changing existing selector/overlap handling. The runner binds the already verified installed application roots in spawned interpreters and restores test import priority, including when a dependency ships its own `tests` package.

The current cloud controller suite and new real-spawn module passed through the actual strict two-worker command: **54 + 3 = 57 PASS, 0 FAIL, 0 SKIP**, exit 0. The 37 successful subtests are separate. Normal return and actual `os._exit(73)` are exercised by each of the three source/installed package cases.

The maintained source workflow keeps every previous selector and adds one complete three-case module and its path filter: **27 → 28 modules**, expected **749 → 752 cases**. Its exact-PR-head binding, Windows/Linux matrix, source-only status and unchanged-source receipts remain intact. YAML and all four embedded Python blocks parse. The full 28-module gate and hosted Windows execution were **NOT_RUN** locally; no application or native build result is claimed.

Independent review by `/root/release_state`: **APPROVE**. Reversing the approved insertions reconstructs the complete original runner and workflow exactly; the guard and new test match the accepted owner implementation byte-for-byte. The primary log, compact hashes and reproducible patch are adjacent.

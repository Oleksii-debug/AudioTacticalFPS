# Committed B recovery: original failure, narrow fix and exact replay

The current product could commit the protected B version and make B runnable, then fail before writing its final complete journal record. B could legitimately save new publication editions, private notes, workspace changes and retained sources. The old recovery path compared that current catalog to the precommit migration defaults and refused to finish.

## Exact revisions and observations

| Revision | Scope | Actual result |
| --- | --- | --- |
| 74659886120f651b4e79561c2258058c5bd255d2 | Original 8b3 product with the two new positive cases | Both DELETE and WAL fail at the old edition-default guard during recovery |
| eb1dd572b7f4bd1d9ccbda3217221d06bc5b5ce8 | Narrow production fix, original regression fixture | DELETE passes; WAL completes both recoveries and every exact-byte check, then the test-owned version read creates empty WAL artifacts |
| 72920e4734412b1c2011ceaa5f3d730ec5babe7d | Same production, corrected fixture observation order | Both focused cases pass; all three complete affected modules pass: 99 passed, zero failures, zero skips |

The production fix admits current canonical V6 data only when the protected anchor proves B was committed. It validates current data before and after owned-program health and rechecks the anchor before completion. It preserves the precommit graph and rollback checks. The tests prohibit any attempt to restore the old program or invert committed data, compare the complete catalog bytes and retained source bytes, and retain later editions/private notes. Invalid health, schema, program and anchor states still refuse recovery.

## WAL fixture correction

The exact shipped version() helper already closes its SQLite connection. A separate diagnostic shows that a mode=ro read of a closed WAL database leaves an empty -wal and 32768-byte -shm even after the connection is closed, without changing the main database. The final test therefore checks for recovery-owned sidecars before opening SQLite for its own assertions. It preserves the identical three-sidecar absence assertion, all byte comparisons and every data assertion. It deletes no sidecar and changes no production code.

## Complete source gate

The exact final checkout was clean before and after the strict repository runner. Its final source inventory also excludes untracked and ignored extras under source, bootstrap, scripts, tests, packaging and pyproject. The runner used two independent per-file test processes under its offline policy:

- tests/security/test_managed_academic_migration.py: 41 passed.
- tests/security/test_managed_maintenance_entry.py: 21 passed.
- tests/security/test_managed_installation.py: 37 passed.

The complete gate is 99 distinct collected cases across three complete modules. The separately reported focused repeats are not added to that total. Exact commands, environment, interpreter, raw logs and JUnit from the focused attempts are retained here. ci_check consumes its own temporary JUnit per file and preserves its strict totals in the raw complete-module log.

This is actual Linux source qualification using real SQLite, service writes, TUF fixtures and native ownership. Windows setup/registry/protected-anchor boundaries remain fixture implementations. No first-party application was built or installed, and no native Windows result is claimed.

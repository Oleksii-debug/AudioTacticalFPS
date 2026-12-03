# Retained admission mutex: one actual Windows source comparison

This receiver checks the concrete library payload observation that runs while
the bridge holds both its ResourceBroker maintenance gate and live writer
lease. The exact empty native gate is
`runtime/resources/.admission.lock`.
The existing snapshot tried to read byte zero even when this file had no
payload. The correction observes its file and handle identity without reading
the locked byte. Nonempty files and similarly named paths remain full payload.

## Immutable source sequence

| Phase | Exact source commit | Required observation |
| --- | --- | --- |
| Genuine A with only the regression added | `025a8c04b454a5b66e383884fed3b39f4d48d74d` | One actual native failed test, with the exact retained-owner byte-zero PermissionError. |
| Corrected genuine A, canonical schema 5 | `091a38bcb776c616e1f734a9064315ec19b1dd8d` | Both complete modules: 8 new and 11 existing cases, no failures or skips. |
| Corrected current B, canonical schema 6 | `b70834a5330a77b69118d55c3f4cf22053636179` | The same two complete modules and exact 19-case requirement. |

The full-tree and application-source identities, canonical schema fingerprints,
source origins and application-distribution absence are checked before and
after each source phase. The negative child has its own corresponding checks.
All checkouts preserve LF bytes and remain free of changed, untracked and
ignored executable-source files.

## What makes the negative result specific

The negative phase runs the original new retained-owner test without changing
a product callable, test callable, snapshot reader or native lock. A separate
Python trace observes an actual PermissionError at the unchanged
`file_snapshot` EOF read. It requires all of the following at that event:

- The exact empty `runtime/resources/.admission.lock` inside the test-owned
  fresh tree, at byte position zero, on the original opened file identity.
- The actual ResourceBroker native Windows lock, current process and thread's
  borrowable maintenance gate, and the live root's actual Windows writer owner.
- The same exception object as the original failing test-call result; setup and
  teardown must both succeed.
- The original single-case JUnit failure and normal release of the original
  owners after their contexts unwind. The observer never releases them.

Missing observation, observer error, an unrelated assertion, nonzero exit alone,
a later cleanup exception, or an incomplete test cannot count as reproduction.
The complete original output, failed JUnit document, provisional/final native
observations, source identities and actual phase exits are retained. A verified
negative result remains `REPRODUCED` with its original exit 1 and failure
count; it is not relabelled as a passing product test.

The two fixed phases call each checkout's unchanged strict `scripts/ci_check.py`
on exactly these full modules:

- `tests/security/test_schema_transition_admission_snapshot.py` — 8 cases.
- `tests/security/test_schema_transition_snapshot_mutex.py` — 11 cases.

The new eight-case module uses actual maintenance/writer/native owners without
reader or lock substitutions. The existing complete root-mutex module also
retains its separate targeted reader-boundary fault-injection cases unchanged.
The final receiver independently rechecks the retained raw logs, JUnit/native
observation, exact phase source identities and precise complete-suite verdicts.

## Runtime and bounded execution

One sequential `windows-2022` job uses explicit CPython 3.11.9 from
`actions/setup-python` and a fresh third-party-only environment. This
matches the existing Windows source-test lineage and exercises the real
FileLock 3.29.0 native backend. It does not qualify the separate packaged
CPython 3.11.18 product runtime.

The existing hash-locked universal source-test and trusted-client dependencies
are reused. The unchanged additional core/dependency pins come from A48 control
`7f44c620af2583d1321f393d377007ac3146e3f6`, requirements blob
`1da21257259de6d29ca5eb397eb7d8bc92edff1e`.
No application wheel, editable package, setup executable or installer is built
or installed. The isolated receiver commands use explicit `-I -B -X utf8`.
The actual strict suite runner retains its own unchanged invocation policy.

The baseline child is bounded at 180 seconds; each complete fixed phase is
bounded at 600 seconds. The workflow admits all three results independently
even if an earlier phase fails, then fails overall unless every required phase
and all 13 portable receiver rejection contracts succeed. The job's 45-minute
outer limit leaves room beyond the sum of its bounded source/dependency steps
for original evidence collection.

## Publication and evidence boundaries

The proposed new branch is
`verification/res11-retained-admission-source-20261203`.
All 62 inherited workflows at the B source were read. Their 44 push receivers
have positive branch filters excluding this literal branch; the other 18 have
no push receiver. Only this new source workflow matches. No PR is created and
existing build/install workflows remain unchanged. The exact blob inventory
and source/dependency declarations are in
`docs/evidence/retained-admission-source-20261203/receiver-audit.json`.

The existing A48 and composed product runs stay unchanged. Their results are
not transferred to these new source identities. The portable contract fixtures
only test receiver rejection and result parsing; their synthetic documents
cannot establish an actual native product outcome.

The original run [47094845597](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47094845597)
remains **FAIL**. Its eleven original portable contracts passed; the actual
Windows negative case reproduced the exact locked-byte PermissionError with
both native owners held and the original exception preserved. Both fixed source
processes exited zero and printed complete 8+11 passing cases. The receiver
incorrectly rejected their existing `elapsed_seconds=0.97`-style suffix.

The verification-only correction retains that exact suffix, including its
two-decimal format and LF/CRLF line endings. It changes no source pin, product
file, native lock, module count or failure/skip condition. Two new contract
methods replay the four actual recorded verdict lines and reject missing or
malformed timing fields. The original synthetic valid-line fixture is corrected
to match the independently read A and B `ci_check.py` formatters.

The corrected thirteen-method receiver, its repeated Windows sequence and
local Python/YAML parsing remain **NOT_RUN** when this follow-up is prepared.
The original raw job log and unmodified FAIL phase receipts are durably retained
in evidence commit `36b0a28987f9061d91ba383ff1a87c99d674d7f1`; no old result is
relabeled as successful.
An installed schema update, signed publisher, program rollback, NVDA and
application packaging remain outside this source comparison.

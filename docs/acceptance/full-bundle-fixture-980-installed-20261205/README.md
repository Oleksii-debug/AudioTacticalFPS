# Selected full-bundle fixture: installed qualification supplement

This supplements the source-only qualification of exact PR child
`980addec8fd351c1b2bb7957b5e9a402676b35c0`, tree
`f9c4405cae1dfd3fd416c9e172e9522447af8d4b`. The selected fixture is
`tests/packaging/test_full_bundle_evidence.py`, blob
`35246069ae9a22f3b0d409af211607af82b8744a`, SHA256
`8ada96ebd9e901d1941476cde49bd3a11349efda7a4a3ce2c0de4a123307e0fb`.

## Actual execution

On Linux CPython 3.11.18 with pytest 9.0.2, the unchanged strict driver executed
the whole 12-case module through the original physical installed environment:

```text
/workspace/scratch/40ce2d5a1198/final-posix539-environment/installed-layout/.venv/bin/python -I -B scripts/ci_check.py --installed --jobs 2 tests/packaging/test_full_bundle_evidence.py
```

Working directory was the owned, clean checkout of exact C980 under
`/workspace/scratch/638a3b4903a2/bundle-installed-980/source/carr-library`.
The original log records **12 PASS, 0 FAIL, 0 SKIP, exit 0** and the explicit
isolated installed-byte check for **489 declared Python files**. Driver elapsed
time is 0.73 seconds. Its 3,166-byte original log SHA256 is
`0b3831f3c155a8e80a4f6d5cc3002cee86ec8402b659f267a8948890dfb329d3`.

The application came from the existing original S64 wheel, SHA256
`0196a0dbc2d03e7e34d4c69c7532ec3ce79f099ec3fc24529f4581a08c0ad732`,
2,877,167 bytes, originally built from
`64bbc03bdecf9461c4376dfb1c5540489fb3c1c5`.
No wheel was built, repacked or reinstalled. No dependency or environment file
was changed. Both ordinary physical package roots are inside the qualified
environment, which has `include-system-site-packages = false`.
All 561 original wheel payload members matched the installed files before and
after execution, and their full before/after hashes are retained. The exact
source checkout, driver, workflow and delegated script remained unchanged.

The original source-only log from the 40ce preparation is copied byte-for-byte
with attribution, SHA256
`24e5da5c501665a1ca1b1af61391c301b8c51dee4b9a118e5dbdc74c7df10426`.
That source execution was not repeated. The installed run has the same ordered
12 node IDs and all-pass outcomes.

## Scope

This is a finite installed-fixture supplement for the already selected 352
variant. It neither replaces that variant with the earlier bba donor nor adds
a mandatory producer gate or restart. Windows execution and canonical owner
artifact acceptance are **NOT_RUN / NOT_GRANTED** by this receipt.
Original prior failures retain their own identities.

The unchanged strict driver validated its JUnit internally and removed its
temporary report. No replacement XML is generated. The original console log,
actual command, source bindings, isolated import origins and complete physical
payload hashes are retained here.

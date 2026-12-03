# Native bridge portable contract receiver

This verification change runs the complete portable contract module from exact
native harness source `a8d6142c24745eeebd299548ad8d0e859efd3d61`
(tree `75f89a95dfd095b048aba91375d5f6bcb0504ad1`). It does not run
the actual Windows installer/update scenario.

The single Ubuntu job creates a fresh CPython 3.11.18 virtual environment without
pip or system site packages. It installs no packages. Independent source and
verification checkouts preserve Git bytes, and the driver checks both exact
identities and absence of changed/untracked/ignored files before and after the
tests. It checks that neither an application distribution nor either application
package has been imported.

The driver parses all four reviewed Python files without importing the native
worker, then loads the complete
`tests/schema_transition/test_native_bridge_contract.py` module. The acceptance
condition is exactly thirteen unique unittest methods executed successfully,
zero errors/failures/skips/expected failures/unexpected successes, unchanged source,
and continued absence of application imports. The existing tests use actual
small synthetic files for parser/receipt boundaries and explicit doubles for
process/installer boundaries; no synthetic executable is run. Only bounded
read-only Git queries are invoked outside the interpreter.

The original unittest log, its measured digest, exact source/runtime identities,
actual method inventory and final result are retained even when a collected test
fails. A missing log/result, interpreter failure or failed final source check
cannot produce a successful job. The workflow always attempts artifact upload.

## Scope of the result

A future PASS here will qualify portable parsing and ownership fixtures only.
It will not qualify installation, Windows native update, production publisher
authority, actual already-built artifacts, or the embedded development A0/A5/B6
input pins. Root must deliberately rebind those future installation inputs to
the qualified corrected sources and their actual artifact receipts.

The fresh proposed branch is
`verification/res11-native-bridge-contracts-20261203`. All sixty-two inherited
workflow blobs match the prior fully read receiver audit; none of their push
filters matches this literal branch. Only the new portable workflow receives
its push. The candidate has no pull request or changed ref.

Source/YAML parsing, portable execution and native execution are **NOT_RUN** at
preparation time because the local executor is unavailable. The source commits
and exact readbacks are retained so this small gate can run independently.

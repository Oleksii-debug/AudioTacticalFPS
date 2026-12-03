# Genuine A0 → A5 → B6 native bridge receiver

This is reviewable receiver source. It does not build packages, create operator
environments, download runtimes or start a workflow. Its native command consumes
already produced, independently admitted artifacts and already prepared
operator environments. No native installation or product outcome has been
executed or established by this candidate.

## Explicit source rebind and still-required runtime inputs

| Role | Exact source | Meaning |
| --- | --- | --- |
| A0 | `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141` | Genuine schema-5 source baseline; its commit is not signed-release provenance. |
| A5 | `091a38bcb776c616e1f734a9064315ec19b1dd8d` | Genuine schema-5 bridge with the retained admission-mutex correction and actual 49-module source qualification. |
| B6 | `d4842a9bc8bd3c44fcd4ee7a55e527668dec9781` | The current composed schema-6 source, including concurrent canonical changes and the translation validation correction. |

A5 source run 47101031670 actually completed all 49 full modules / 846 passing
cases on both Linux and Windows. The Windows source runner was CPython 3.11.9;
that evidence is distinct from the exact CPython 3.11.18 native controller.

B6 is bound to the exact source receiver
`2399c20eddfa9a70d4e0e9fd344d4441c349d65e`. Its complete platform gates
are pending. Native admission requires their actual original per-phase records;
a planned manifest, an older B source result or an aggregate-only report cannot
satisfy this boundary. No B build, installer, prepared operator host or installed
update result is asserted by this rebind.

The earlier a8d614 development source and its actual 13 portable contract passes
keep their original attribution. No old native outcome exists to transfer.

## Supplied input contract

`schema_bridge_native_contract.py` is standard-library-only. It runs no
subprocess, application import or database operation. Its immutable result is
a test input observation, not a `VerifiedPackage`, publisher approval or
maintenance lease.

The top-level JSON has exactly these fields:

| Field | Exact meaning |
| --- | --- |
| `schema` | `carr-native-schema-bridge-input/2` |
| `authority` | `ISOLATED_SYNTHETIC_TEST_ONLY` |
| `repositories` | Separate ordinary absolute local checkouts for `a0`, `a5`, `b6`. |
| `builds` | The exact already-produced artifacts below for each of those roles. |
| `hosts` | Two separate already-prepared external operator-host receipts, `a0` and `a5`. |
| `qualification` | The original A49 Linux/Windows reports and all seven original B phase reports per OS, with exact source/control identities. |

Every artifact reference has exactly `path`, positive `bytes` and a complete
lowercase `sha256`. Inputs are ordinary unlinked local files; redirected
parents, aliases, changing file identities, duplicate JSON keys and nonfinite
values are refused. Receipts and archives have explicit finite bounds.

Each build contains:

- `wheel` and `wheel_receipt`. Genuine A0/A5 use the exact six-field result
  of their committed `packaging/source_wheel.py::verify_application_wheel`
  oracle. Current B uses that oracle\'s exact seven-field result, including
  `source_tree` equal to the full selected Git repository tree. A `src` subtree,
  a missing tree, extra fields or adding this new field to an old A receipt is
  refused. The native controller independently repeats the role\'s exact committed
  oracle against Git and requires the complete returned object to equal the
  receipt; no field is discarded.
- `setup` and `setup_receipt`. The actual compiled setup digest, length,
  source commit, application version, bundle digest, toolchain record and all
  seven captured maintenance helper hashes are required. Helper bytes are
  independently matched against the exact selected commit before any installer
  is executed.
- `target` and `target_receipt` for A5 and B6. They must be the existing
  stored two-member managed-update artifact: exactly the admitted
  `ResonanceSetup.exe` and literal `setup-build.json` bytes. The archive,
  receipt, every member length and the complete embedded setup digest are
  independently checked. A0 uses explicit null target fields because its setup
  is installed directly.

No package or receipt is treated as production signing authority. The receiver
uses fresh isolated test keys for its local TUF repository. They authenticate
only the exact test targets and the separately signed, fixed academic
publication-edition 5→6 plan.

### External host receipt

Each host receipt has exactly:

`schema, source_commit, wheel_sha256, python, prefix, site_packages, python_sha256, python_version, payload_sha256`.

The schema is `carr-native-schema-host-input/1`, the version is the actual
`[3, 11, 18]`, the interpreter is `prefix/Scripts/python.exe`, and the
packages are under `prefix/Lib/site-packages`. The complete actual
`carr_library` and `bootstrap` payloads must equal their exact verified
wheel. The payload checksum hashes canonical sorted ASCII JSON with one
trailing newline, produced by the contract's `json_bytes` function.

The actual child rechecks its executable digest, prefix, package discovery,
distribution version, every package file and all loaded origins. Its exact
source loader compiles the admitted bytes and does not execute a cached pyc.
The A5 maintenance command additionally performs its unchanged committed
wheel/host/helper admission before importing the coordinator. B never supplies
A's maintenance code.

These operator hosts must be prepared by the separately authorized packaging
step. This receiver neither installs a wheel into them nor manufactures a
successful host receipt.

### Source qualification documents

A5 requires the exact original 49 named complete modules and each actually
observed positive case count, totaling 846 passes, zero failures/skips and exit0
on both platforms. Its genuine schema5 and fingerprint, complete source tree,
actual source-test runtime and source-before/after identity must match.

For each OS, B6 qualification contains exact file references named
`identity`, `common`, `platform`, `media`, `loopback`, `mixed`, `final`.
The frozen full-module manifest is copied byte-for-byte into
`scripts/schema_bridge_native_suites.json`; its SHA256 and the original
receiver's commit, full control tree and driver SHA256 are fixed. Every supplied
phase must match that source/control identity before and after execution.

All strict groups retain positive complete-module results and zero failures,
skips and nonzero exits. The full mixed modules retain their 16 actual node
identities. Linux permits only the one named Windows-only skip and requires the
other 15 cases to pass. Windows permits only the seven named POSIX-only skips
and requires the other nine to pass. Missing, duplicate, substituted or
unexpectedly skipped nodes fail admission even when aggregate counts match.
The original Windows media receipt must be unchanged before and after its real
complete media modules.

Final counts are 193 modules on Linux and 200 on Windows, including the three
complete loopback modules. Aggregated case counts must equal every supplied
module row, and the final skip count must be the explicit native-platform
obligation. This receiver does not call those overall results zero-skip.

The input schema is now version2 because B source qualification contains the
seven original phase records instead of one aggregate record. This does not
change the production updater's v1 schema-equality admission, the signed
transition plan or protected commit semantics.

## Actual native sequence

The command is
`scripts/windows_schema_bridge_native_smoke.py`.
It requires the input file plus its independently retained SHA256, the exact
control commit, new disjoint work and evidence directories, a bounded timeout,
and explicit `--disposable-windows-account`. The account must have no existing
Resonance installation or menu folder. The runtime is Windows x64 CPython
3.11.18 with `-I -B -X utf8`, the existing pinned trusted-client/native-lock
closure, and no installed application in the controller environment.

Receipt, artifact-byte and prepared-host validation completes before even
read-only Git commands. Git then establishes exact clean checkouts and repeats
the committed wheel oracle and captured-helper checks. Only after that complete
admission can the native scenario start.

1. Install the exact already-produced A0 source-baseline setup into its fresh
   owned Unicode path. The copied executable remains under one retained read
   handle through the complete owned installer family; its actual handle/path
   identity, length and SHA256 are rechecked before and after execution, including
   a failed command. An actual installed A0 process creates the synthetic
   Ukrainian/Slovak source and private bibliography note through public APIs.
   Source bytes, quote, original catalog identity and reference identity become
   the independently retained baseline.
2. Provision one fresh nonce-bound test identity in the real Windows Credential
   Vault after proving that identity absent. The actual unchanged A0 ordinary
   TUF client and managed updater perform the **same-schema** hop to A5.
   The source and program identities are rechecked. This is a separate case
   from the later schema transition.
3. Show that the ordinary A5 updater still refuses a schema-6 application
   target. Invoke the real external `schema_bridge.py` host-description and
   `review` commands, retaining their literal source/wheel/host proofs.
4. Start one independently owned fault worker. It waits for the real paired
   transaction journal, validates the exact published preparation, intent,
   program proof and pairing through the genuine shared record parser, and
   acquires a **normal writer lease only on that fresh staged-data root**.
   It revalidates that root's identity and original V5 database before emitting
   the handshake. The parent confirms the actual worker PID remains alive.
5. Run the real external A5 `apply` command while that staged writer remains
   held. Acceptance requires the observed nonzero fixed staged-health-helper
   boundary and the matching handshake. The fault worker releases normally only
   after the actual apply process family has settled. It never touches the live
   root's lease, a journal, migration code or signatures.
6. Independently verify restored A5 program bytes, wrapper/registration and
   genuine live V5 bytes before reopening them with the actual installed A5.
   The protected anchor must still identify A5. Run the real external
   `recover` command and verify/restore the genuine pre-migration backup
   into a separate fresh root.
7. Use new recovery/cache directories and a fresh real review for the successful
   A5→B6 attempt. The separately signed plan, normal native installation lease,
   retained admission/writer owners, installed B staged helper, paired journal
   and protected commit are all the actual production paths.
8. Use an actual installed B process to change the publication edition and
   private note and add another source. Select supported closed WAL mode for
   this fixture. A's external process observes current raw files without
   constructing A's LibraryApp or opening the live V6 database with SQLite.
9. Run the real external A5 `recover` after the successful protected commit.
   Require every current B database/payload byte to remain identical. Reopen
   with actual installed B and verify the later edition, private note and new
   source as well as the unchanged original source and quote.
10. Perform only the owned standard uninstall, remove only the owned test
    credential after uninstall succeeds, and recheck all source/host/input
    identities. If uninstall fails, keep the protected identity available for
    real recovery and retain that failure.

### A0 admission boundary

The exact A0 source baseline has no bridge `_maintenance_gate` API. Its
ordinary updater still uses its unchanged actual installation and writer
guards. The receiver observes the exclusively owned synthetic library idle
before and after that ordinary transaction; it does not claim a retained
A5-style resource gate for this old baseline. It does not shim an API or hold
A0's ordinary gate across the baseline's own backup.

The A5→B6 command must retain all of its genuine owners. The separately found
nested admission-file observation bug is not hidden or bypassed by this
receiver.

### Fault and cleanup evidence

The failed helper's internal stderr is suppressed by the actual existing A
runner. The receiver therefore reports only what it observes:
`fixed_staged_helper_nonzero_after_staged_writer_handshake`.
The hidden child-error reason remains `NOT_OBSERVED`. It does not claim an
unseen particular traceback or inject a false health result.

Every external application/installer/helper command is an actual owned Windows
Job family. Natural completion includes descendants; failure cleanup settles
that same family before the command log closes or the caller releases its
ownership scope. Startup/PID-observation failures retain ownership. Cleanup
and evidence failures cannot overwrite a prior failure or become success.
Original command logs, phase outcomes, source admission, synthetic public
publisher metadata, protected-state observations and final state are retained.

Success requires the complete ordered 20-step scenario, all native families
quiescent, no cleanup error, exact preserved later B bytes and unchanged inputs.
A partial MainLoop/process exit, an unverified failed command, or an incomplete
final record cannot count as native acceptance. The owned work remains for
review rather than being removed with a broad recursive cleanup.

## Portable source contracts and current limits

`tests/schema_transition/test_native_bridge_contract.py` has 17 portable
unittest methods with multiple boundary cases. It uses small actual synthetic
files for artifact/receipt validation and explicit doubles for the controller's
ownership/error boundary. It never runs a setup, Python product process or
native updater. Cases reject missing/mismatched wheel/setup/target receipts
before any external command, altered installed-host files, rebound/partial
source proofs, aliases, unrelated fault results, incomplete final sequences,
postcommit byte loss and lost process/credential ownership.

The original 13 portable methods on exact `a8d6142c24745eeebd299548ad8d0e859efd3d61`
actually passed the independent source-only run `47099262648`, job `144228374772`,
on CPython 3.11.18. That run executed no application, setup or native updater.
This later role-specific wheel-receipt correction adds one method with seven
rejection variants and updates the synthetic B fixture to the actual seven-field
oracle shape. That correction's 14-method gate is **NOT_RUN**. This explicit source-proof
rebind adds three more methods for missing phases/modules, exact mixed-node
obligations and aggregate/media consistency, for 17 planned methods. Their
execution is **NOT_RUN**; no old result is transferred.

The actual native sequence remains **NOT_RUN**. This correction creates no
workflow or ref. Actual release provenance, production publisher authorization,
Authenticode qualification, NVDA and deliberate crash-window execution are not
claimed. The final corrected source identities, complete artifact receipts and
already admitted native environments remain prerequisites for the explicit
later installation phase.
